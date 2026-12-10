from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from tgbot.context import AppContext
from tgbot.db.base import utcnow
from tgbot.db.models import ChatMember
from tgbot.services import activity, links, moderation
from tgbot.services.antiflood import count_mentions, tracker
from tgbot.services.common import (
    ensure_member,
    get_chat_settings,
    get_member,
    merged_config,
    upsert_chat,
    upsert_user,
)
from tgbot.services.permissions import is_chat_admin
from tgbot.services.seed import seed_chat
from tgbot.utils.telegram import chat_is_group, media_payload, message_entities, message_text


def _event_chat(event: TelegramObject) -> Any:
    chat = getattr(event, "chat", None)
    if chat is not None:
        return chat
    message = getattr(event, "message", None)
    return getattr(message, "chat", None)


def _event_user(event: TelegramObject) -> Any:
    user = getattr(event, "from_user", None)
    if user is not None:
        return user
    reaction_user = getattr(event, "user", None)
    if reaction_user is not None:
        return reaction_user
    update = getattr(event, "new_chat_member", None)
    if update is not None:
        return getattr(update, "user", None)
    return None


class DbSessionMiddleware(BaseMiddleware):
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with self.ctx.db.session() as session:
            data["session"] = session
            return await handler(event, data)


class ContextMiddleware(BaseMiddleware):
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    async def __call__(self, handler, event, data):  # type: ignore[no-untyped-def]
        session = data["session"]
        chat_obj = _event_chat(event)
        user_obj = _event_user(event)
        user = None
        chat = None
        member: ChatMember | None = None
        settings = None
        is_admin = False

        if user_obj is not None:
            user = await upsert_user(session, user_obj)
            data["user"] = user

        if chat_obj is not None and chat_is_group(chat_obj):
            chat = await upsert_chat(session, chat_obj, added_by=user)
            settings = await get_chat_settings(session, chat.id)
            await seed_chat(session, chat.id)
            if user is not None:
                member = await get_member(session, chat.id, user.id)
                if member is None:
                    member = await ensure_member(session, chat, user)
                is_admin = self.ctx.settings.is_owner(user.tg_id) or await is_chat_admin(
                    data["bot"], chat.tg_id, user.tg_id
                )
                if is_admin and member is not None and member.status not in {"creator", "administrator"}:
                    member.status = "administrator"
                    member.updated_at = utcnow()
            data.update(
                {
                    "chat": chat,
                    "chat_settings": settings,
                    "settings": settings,
                    "member": member,
                    "is_admin": is_admin,
                }
            )

        data.setdefault("chat", None)
        data.setdefault("chat_settings", None)
        data.setdefault("settings", None)
        data.setdefault("member", None)
        data["app_settings"] = self.ctx.settings
        data["is_admin"] = is_admin
        return await handler(event, data)


class ActivityMiddleware(BaseMiddleware):
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    async def __call__(self, handler, event, data):  # type: ignore[no-untyped-def]
        message = event if isinstance(event, Message) else None
        if (
            message is not None
            and data.get("chat")
            and data.get("settings")
            and data.get("user")
            and data.get("member")
            and not data["user"].is_bot
        ):
            text = message_text(message)
            if (
                text
                and not text.startswith("/")
                and message.content_type
                not in {
                    "new_chat_members",
                    "left_chat_member",
                    "new_chat_title",
                    "new_chat_photo",
                    "delete_chat_photo",
                    "pinned_message",
                    "video_chat_started",
                    "video_chat_ended",
                    "video_chat_participants_invited",
                    "migrate_to_chat_id",
                    "migrate_from_chat_id",
                }
            ):
                result = await activity.record_activity(
                    data["session"],
                    data["chat"],
                    data["user"],
                    data["member"],
                    data["settings"],
                    tg_message_id=message.message_id,
                    text=text,
                    media=media_payload(message),
                    reply_to_tg_id=message.reply_to_message.message_id if message.reply_to_message else None,
                )
                data["activity_result"] = result
        return await handler(event, data)


class GuardMiddleware(BaseMiddleware):
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx

    async def __call__(self, handler, event, data):  # type: ignore[no-untyped-def]
        if not isinstance(event, Message):
            return await handler(event, data)
        chat = data.get("chat")
        settings = data.get("settings")
        user = data.get("user")
        member = data.get("member")
        if not all([chat, settings, user, member]) or data.get("is_admin") or user.is_bot:
            return await handler(event, data)
        text = message_text(event)
        if not text or text.startswith("/"):
            return await handler(event, data)

        session = data["session"]
        bot = data["bot"]

        stop = await links.enforce_stopwords(
            bot, session, chat, settings, user, member, event, is_admin=False
        )
        if not stop["ok"]:
            return None

        link_result = await links.enforce_links(
            bot, session, chat, settings, user, member, event, is_admin=False
        )
        if not link_result["ok"]:
            return None

        flood_cfg = merged_config(settings, "antiflood")
        if flood_cfg.enabled:
            violation = tracker.check(
                chat_id=chat.id,
                user_id=user.id,
                text=text,
                mentions_count=count_mentions(text, message_entities(event)),
                window_seconds=flood_cfg.window_seconds,
                max_messages=flood_cfg.max_messages,
                duplicate_count=flood_cfg.duplicate_count,
                duplicate_window_seconds=flood_cfg.duplicate_window_seconds,
                max_mentions=flood_cfg.max_mentions,
            )
            if violation is not None:
                if flood_cfg.delete:
                    await moderation.delete_message_safe(bot, chat.tg_id, event.message_id)
                await moderation.mute(
                    bot,
                    session,
                    chat,
                    user,
                    member,
                    minutes=flood_cfg.mute_minutes,
                    reason=f"Антифлуд: {violation.detail}",
                    source="antiflood",
                    message_id=event.message_id,
                )
                return None

        ai_cfg = merged_config(settings, "ai")
        if ai_cfg.enabled and ai_cfg.moderation_enabled and len(text) > 15:
            result = await self.ctx.ai.moderate(
                text,
                session=session,
                chat_id=chat.id,
                user_id=user.id,
            )
            if result.get("toxic") and float(result.get("score", 0)) >= ai_cfg.moderation_threshold:
                await moderation.delete_message_safe(bot, chat.tg_id, event.message_id)
                await moderation.mute(
                    bot,
                    session,
                    chat,
                    user,
                    member,
                    minutes=60,
                    reason=f"AI-модерация: {result.get('reason', '')}",
                    source="ai",
                    message_id=event.message_id,
                )
                return None

        return await handler(event, data)


class PrivateChatMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):  # type: ignore[no-untyped-def]
        return await handler(event, data)
