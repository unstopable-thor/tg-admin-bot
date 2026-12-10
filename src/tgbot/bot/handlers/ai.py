from __future__ import annotations

import re
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.bot.helpers import command_args
from tgbot.config import Settings
from tgbot.context import AppContext
from tgbot.db.models import Chat, ChatSettings, User
from tgbot.db.models import Message as MessageModel
from tgbot.schemas.settings import AIConfig
from tgbot.services.activity import store_message
from tgbot.services.ai import AIUnavailable, BudgetExceeded
from tgbot.services.common import get_chat_settings, merged_config
from tgbot.utils.telegram import message_entities, message_text
from tgbot.utils.text import split_plain_text

router = Router(name="ai")
_cooldowns: dict[tuple[int, int], float] = {}


def _mentioned(message: Message, bot_username: str) -> bool:
    for entity in message_entities(message):
        etype = getattr(entity, "type", "")
        if etype == "mention":
            text = message_text(message)
            mention = text[entity.offset : entity.offset + entity.length].lstrip("@").lower()
            if bot_username and mention == bot_username.lower():
                return True
        if etype == "text_mention" and getattr(entity, "user", None):
            if getattr(entity.user, "is_bot", False):
                return True
    return False


def _check_cooldown(chat_id: int, user_id: int, seconds: int) -> bool:
    if seconds <= 0:
        return True
    key = (chat_id, user_id)
    now = time.monotonic()
    last = _cooldowns.get(key, 0)
    if now - last < seconds:
        return False
    _cooldowns[key] = now
    return True


async def _send_long(message: Message, text: str) -> list[int]:
    ids: list[int] = []
    for chunk in split_plain_text(text, 3900):
        sent = await message.reply(chunk, disable_web_page_preview=True, parse_mode=None)
        ids.append(sent.message_id)
    return ids


async def _private_ai_chat(session: AsyncSession, user: User) -> tuple[Chat, ChatSettings]:
    """Private AI conversations use a hidden Chat row so history and usage work."""
    chat = (
        await session.execute(select(Chat).where(Chat.tg_id == user.tg_id, Chat.type == "private"))
    ).scalar_one_or_none()
    if chat is None:
        chat = Chat(
            tg_id=user.tg_id,
            type="private",
            title=f"AI · {user.display_name}",
            is_active=True,
            member_count=1,
        )
        session.add(chat)
        await session.flush()
        ai_config = AIConfig().model_dump(mode="json")
        ai_config["enabled"] = True
        ai_config["auto_reply"] = True
        ai_config["triggers"] = {**ai_config["triggers"], "private": True}
        session.add(ChatSettings(chat_id=chat.id, ai=ai_config))
        await session.flush()
    settings = await get_chat_settings(session, chat.id)
    return chat, settings


async def _store_private_message(
    session: AsyncSession, chat: Chat, user: User, message: Message, text: str
) -> None:
    await store_message(
        session,
        chat,
        user,
        tg_message_id=message.message_id,
        text=text,
        media={},
    )


async def _generate(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    ctx: AppContext,
    chat: Chat,
    chat_settings: ChatSettings,
    user: User,
    prompt: str,
    *,
    image_bytes: bytes | None = None,
    force: bool = False,
) -> None:
    cfg = merged_config(chat_settings, "ai")
    if not force and not _check_cooldown(chat.id, user.id, cfg.cooldown_seconds):
        return
    await bot.send_chat_action(chat.tg_id, ChatAction.TYPING)
    try:
        result = await ctx.ai.generate_reply(
            session,
            chat,
            chat_settings,
            user,
            prompt,
            image_bytes=image_bytes,
            exclude_message_id=message.message_id,
        )
    except BudgetExceeded:
        await message.reply("⏳ Дневной лимит AI для этого чата исчерпан. Попробуйте завтра.")
        return
    except AIUnavailable as exc:
        await message.reply(f"🤖 AI недоступен: {exc}", parse_mode=None)
        return
    except Exception:
        await message.reply("🤖 Не удалось получить ответ. Попробуйте позже.")
        return
    if not result.text:
        await message.reply("🤖 Пустой ответ модели.")
        return
    ids = await _send_long(message, result.text)
    chunks = split_plain_text(result.text, 3900)
    for index, tg_id in enumerate(ids):
        session.add(
            MessageModel(
                chat_id=chat.id,
                tg_message_id=tg_id,
                role="assistant",
                text=chunks[index] if index < len(chunks) else result.text[:4000],
                media={},
            )
        )
    await session.flush()


@router.message(Command("ai"))
async def cmd_ai(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    ctx: AppContext,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if user is None:
        return
    if chat is None or chat_settings is None:
        if not app_settings.ai_available:
            await message.reply("AI не настроен: добавьте AI_API_KEY в .env.")
            return
        chat, chat_settings = await _private_ai_chat(session, user)
    cfg = merged_config(chat_settings, "ai")
    if not cfg.enabled:
        await message.reply("AI выключен для этого чата. Включите его в веб-панели.")
        return
    prompt = command_args(message)
    if not prompt and message.reply_to_message:
        prompt = message_text(message.reply_to_message)
    if not prompt:
        await message.reply("Напишите вопрос: /ai &lt;вопрос&gt;")
        return
    if message.chat.type == "private":
        await _store_private_message(session, chat, user, message, prompt)
    await _generate(message, bot, session, ctx, chat, chat_settings, user, prompt)


@router.message(Command("summary"))
async def cmd_summary(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    ctx: AppContext,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if user is None:
        return
    if chat is None or chat_settings is None:
        if not app_settings.ai_available:
            await message.reply("AI не настроен: добавьте AI_API_KEY в .env.")
            return
        chat, chat_settings = await _private_ai_chat(session, user)
    cfg = merged_config(chat_settings, "ai")
    if not cfg.enabled:
        await message.reply("AI выключен для этого чата.")
        return
    raw = command_args(message).strip()
    limit = int(raw) if raw.isdigit() else 100
    await bot.send_chat_action(chat.tg_id, ChatAction.TYPING)
    try:
        result = await ctx.ai.summarize(session, chat, chat_settings, limit=limit)
    except (AIUnavailable, BudgetExceeded) as exc:
        await message.reply(f"🤖 {exc}", parse_mode=None)
        return
    await _send_long(message, result.text)


@router.message(F.chat.type.in_({"group", "supergroup"}))
async def on_group_message(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    ctx: AppContext,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if chat is None or chat_settings is None or user is None or user.is_bot:
        return
    if not message.text and not message.caption and not message.photo:
        return
    cfg = merged_config(chat_settings, "ai")
    if not cfg.enabled:
        return
    text = message_text(message)
    if text.startswith("/"):
        return
    triggers = cfg.triggers
    username = app_settings.bot_username or ""
    reply_to_bot = bool(
        message.reply_to_message
        and message.reply_to_message.from_user
        and message.reply_to_message.from_user.is_bot
    )
    keyword_hit = any(
        keyword.lower() in (text or "").lower() for keyword in triggers.keywords if keyword.strip()
    )
    mentioned = bool(triggers.mention and _mentioned(message, username))
    name = (triggers.name or "").strip()
    name_hit = bool(name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text or "", flags=re.IGNORECASE))
    random_hit = bool(
        triggers.random_chance and (int(time.time() * 1000) % 100) < int(triggers.random_chance)
    )
    triggered = (
        mentioned
        or reply_to_bot
        or name_hit
        or (keyword_hit and cfg.auto_reply)
        or (random_hit and cfg.auto_reply)
    )
    if not triggered:
        return
    prompt = text or (message.caption or "")
    image_bytes = None
    if message.photo and cfg.vision_enabled:
        try:
            photo = message.photo[-1]
            downloaded = await bot.download(photo)
            image_bytes = downloaded.read() if downloaded else None
        except Exception:
            image_bytes = None
    if not prompt and image_bytes is None:
        return
    if not prompt:
        prompt = "Опиши изображение и ответь на вопрос пользователя."
    await _generate(
        message,
        bot,
        session,
        ctx,
        chat,
        chat_settings,
        user,
        prompt,
        image_bytes=image_bytes,
        force=reply_to_bot or mentioned or name_hit,
    )


@router.message(F.chat.type == "private")
async def on_private_message(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    ctx: AppContext,
    app_settings: Settings,
    user: User | None = None,
) -> None:
    if user is None or user.is_bot or not app_settings.ai_available:
        return
    text = message_text(message)
    if text.startswith("/"):
        return
    if not text and not message.photo:
        return
    chat, chat_settings = await _private_ai_chat(session, user)
    cfg = merged_config(chat_settings, "ai")
    if not cfg.enabled:
        return
    prompt = text or (message.caption or "")
    await _store_private_message(session, chat, user, message, prompt)
    image_bytes = None
    if message.photo and cfg.vision_enabled:
        try:
            downloaded = await bot.download(message.photo[-1])
            image_bytes = downloaded.read() if downloaded else None
        except Exception:
            image_bytes = None
    if not prompt:
        prompt = "Опиши изображение и ответь на вопрос пользователя."
    await _generate(
        message,
        bot,
        session,
        ctx,
        chat,
        chat_settings,
        user,
        prompt,
        image_bytes=image_bytes,
    )
