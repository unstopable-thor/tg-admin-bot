from __future__ import annotations

from aiogram import Bot, Router
from aiogram.filters import BaseFilter
from aiogram.types import ChatMemberUpdated, Message, MessageReactionUpdated
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.models import Chat, ChatSettings
from tgbot.services import captcha, cleanup, gamification, restrictions
from tgbot.services.cleanup import service_kind
from tgbot.services.common import (
    ensure_member,
    get_member,
    upsert_user,
    write_audit,
)
from tgbot.services.permissions import bot_chat_admin
from tgbot.services.seed import seed_chat
from tgbot.services.welcome import send_welcome
from tgbot.utils.text import escape_html

router = Router(name="service")


class ServiceMessageFilter(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        return service_kind(message) is not None


@router.my_chat_member()
async def on_my_chat_member(
    event: ChatMemberUpdated,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
) -> None:
    if chat is None:
        return
    status = getattr(event.new_chat_member, "status", "")
    if status in {"left", "kicked"}:
        chat.is_active = False
        chat.bot_is_admin = False
    else:
        chat.is_active = True
        is_admin, rights = await bot_chat_admin(bot, chat.tg_id)
        chat.bot_is_admin = is_admin
        chat.bot_rights = rights
        await seed_chat(session, chat.id)
    await write_audit(
        session,
        action="bot.membership",
        actor_type="telegram",
        actor_id=event.from_user.id if event.from_user else None,
        chat_id=chat.id,
        payload={"status": status},
    )
    if chat.added_by_id is None and event.from_user:
        actor = await upsert_user(session, event.from_user)
        chat.added_by_id = actor.id
    if status not in {"left", "kicked"} and app_settings.owners:
        owner_id = app_settings.owners[0]
        try:
            await bot.send_message(
                owner_id,
                f"✅ Бот добавлен в чат «{escape_html(chat.title)}».\n"
                f"Панель: {app_settings.web_public_url.rstrip('/')}/chats/{chat.id}",
            )
        except Exception:
            pass


@router.chat_member()
async def on_chat_member(
    event: ChatMemberUpdated,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
) -> None:
    if chat is None or chat_settings is None:
        return
    target = event.new_chat_member.user
    if target.is_bot:
        return
    user = await upsert_user(session, target)
    old_status = getattr(event.old_chat_member, "status", "")
    new_status = getattr(event.new_chat_member, "status", "member")
    member = await get_member(session, chat.id, user.id)
    is_join = old_status in {"left", "kicked"} and new_status in {"member", "restricted"}
    if member is None:
        member = await ensure_member(session, chat, user, status=new_status)
    else:
        member.status = new_status
    if new_status == "restricted":
        member.muted_until = getattr(event.new_chat_member, "until_date", None)
    if is_join:
        check = await restrictions.check_new_member(bot, session, chat, chat_settings, user, member)
        if check.get("issues") and check.get("action") in {"kick", "ban"}:
            return
        await send_welcome(bot, session, chat, chat_settings, user, member)
        await captcha.create_captcha(bot, session, chat, chat_settings, user, member)
    elif new_status in {"left", "kicked"}:
        member.status = "left"
    await write_audit(
        session,
        action="member.status",
        actor_type="telegram",
        actor_id=event.from_user.id if event.from_user else None,
        chat_id=chat.id,
        entity_type="user",
        entity_id=user.id,
        payload={"old": old_status, "new": new_status},
    )


@router.message(ServiceMessageFilter())
async def on_service_message(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
) -> None:
    if chat is None or chat_settings is None:
        return
    await cleanup.cleanup_service_message(bot, session, chat, chat_settings, message)


@router.message_reaction()
async def on_reaction(
    event: MessageReactionUpdated,
    session: AsyncSession,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
) -> None:
    if chat is None or chat_settings is None:
        return
    reactor = getattr(event, "user", None)
    if reactor is None or reactor.is_bot:
        return
    old_emojis = {getattr(item, "emoji", None) for item in (event.old_reaction or [])}
    new_emojis = {getattr(item, "emoji", None) for item in (event.new_reaction or [])}
    added = new_emojis - old_emojis
    if not added & {"👍", "❤", "🔥", "👏"}:
        return
    voter = await upsert_user(session, reactor)
    await gamification.apply_reputation_vote(
        session,
        chat,
        chat_settings,
        voter=voter,
        message_tg_id=event.message_id,
        value=1,
    )
