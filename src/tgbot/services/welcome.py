from __future__ import annotations

import asyncio
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatMember, ChatSettings, Rank, User
from tgbot.services.common import merged_config
from tgbot.services.ranks import rank_for_points
from tgbot.utils.text import escape_html, sanitize_telegram_html, truncate

CAPTION_LIMIT = 1024


def build_keyboard(settings: ChatSettings) -> InlineKeyboardMarkup | None:
    buttons: list[tuple[str, str]] = []
    for item in settings.welcome_buttons or []:
        label = str(item.get("label", "")).strip()
        url = str(item.get("url", "")).strip()
        if label and url.startswith(("http://", "https://")):
            buttons.append((label, url))
    for item in settings.social_links or []:
        if not item.get("enabled", True):
            continue
        label = str(item.get("label", "")).strip()
        url = str(item.get("url", "")).strip()
        if label and url.startswith(("http://", "https://")):
            buttons.append((label, url))

    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for label, url in buttons:
        if url in seen:
            continue
        seen.add(url)
        unique.append((label, url))
    if not unique:
        return None
    rows: list[list[InlineKeyboardButton]] = []
    for index in range(0, len(unique), 2):
        pair = unique[index : index + 2]
        rows.append([InlineKeyboardButton(text=label, url=url) for label, url in pair])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def render_welcome(
    template: str,
    *,
    user: User,
    chat: Chat,
    member: ChatMember | None,
    rank: Rank | None,
) -> str:
    values = {
        "name": escape_html(user.first_name or user.display_name),
        "username": escape_html(f"@{user.username}" if user.username else user.display_name),
        "chat": escape_html(chat.title),
        "rank": escape_html(rank.name if rank else "—"),
        "points": str(member.points if member else 0),
    }
    rendered = sanitize_telegram_html(template or "")
    for key, value in values.items():
        rendered = rendered.replace("{" + key + "}", value)
    return rendered


async def _auto_delete(bot: Bot, chat_id: int, message_ids: list[int], seconds: int) -> None:
    if seconds <= 0:
        return
    await asyncio.sleep(seconds)
    for message_id in message_ids:
        try:
            await bot.delete_message(chat_id, message_id)
        except TelegramAPIError:
            pass


async def send_welcome(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    user: User,
    member: ChatMember | None,
) -> list[int]:
    if not settings.welcome_enabled:
        return []
    rank = None
    if member and member.rank_id:
        rank = await session.get(Rank, member.rank_id)
    elif member:
        rank = await rank_for_points(session, chat.id, member.points)

    text = render_welcome(
        settings.welcome_text,
        user=user,
        chat=chat,
        member=member,
        rank=rank,
    )
    keyboard = build_keyboard(settings)
    sent_ids: list[int] = []
    try:
        if settings.welcome_media_type and settings.welcome_media_file_id:
            caption = text if len(text) <= CAPTION_LIMIT else ""
            method: Any = {
                "photo": bot.send_photo,
                "video": bot.send_video,
                "animation": bot.send_animation,
            }.get(settings.welcome_media_type)
            if method is not None:
                msg = await method(
                    chat.tg_id,
                    settings.welcome_media_file_id,
                    caption=caption or None,
                    parse_mode="HTML",
                    reply_markup=keyboard,
                )
                sent_ids.append(msg.message_id)
                if not caption:
                    follow = await bot.send_message(
                        chat.tg_id,
                        text,
                        parse_mode="HTML",
                        disable_web_page_preview=True,
                    )
                    sent_ids.append(follow.message_id)
            else:
                msg = await bot.send_message(
                    chat.tg_id,
                    text,
                    parse_mode="HTML",
                    reply_markup=keyboard,
                    disable_web_page_preview=True,
                )
                sent_ids.append(msg.message_id)
        else:
            msg = await bot.send_message(
                chat.tg_id,
                truncate(text, 4096),
                parse_mode="HTML",
                reply_markup=keyboard,
                disable_web_page_preview=True,
            )
            sent_ids.append(msg.message_id)
    except TelegramAPIError:
        return []

    if settings.welcome_auto_delete_seconds > 0:
        asyncio.create_task(_auto_delete(bot, chat.tg_id, sent_ids, settings.welcome_auto_delete_seconds))
    return sent_ids


def welcome_required_rights(settings: ChatSettings) -> list[str]:
    return []


def onboarding_checklist(settings: ChatSettings, rights: dict[str, Any]) -> list[dict[str, Any]]:
    cleanup = merged_config(settings, "service_cleanup")
    checks = [
        {
            "key": "delete_messages",
            "label": "Удаление сообщений",
            "required": bool(cleanup.enabled),
            "ok": bool(rights.get("delete_messages")),
        },
        {
            "key": "restrict_members",
            "label": "Ограничение участников",
            "required": bool(merged_config(settings, "captcha").enabled),
            "ok": bool(rights.get("restrict_members")),
        },
        {
            "key": "invite_users",
            "label": "Приглашения",
            "required": False,
            "ok": bool(rights.get("invite_users")),
        },
        {
            "key": "post_messages",
            "label": "Публикация постов",
            "required": False,
            "ok": bool(rights.get("post_messages")),
        },
    ]
    return checks
