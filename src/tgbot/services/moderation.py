from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatPermissions
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatMember, ChatSettings, ModerationAction, User
from tgbot.services.common import merged_config
from tgbot.services.permissions import get_member_by_tg
from tgbot.utils.time import as_aware_utc, format_duration, now_utc

MUTED = ChatPermissions(can_send_messages=False)
EVERYTHING = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
    can_react_to_messages=True,
    can_change_info=True,
    can_invite_users=True,
    can_pin_messages=True,
    can_manage_topics=True,
)


async def record_action(
    session: AsyncSession,
    chat: Chat,
    *,
    action: str,
    target: User | None = None,
    actor: User | None = None,
    reason_code: str | None = None,
    reason_text: str | None = None,
    source: str = "manual",
    until: datetime | None = None,
    telegram_message_id: int | None = None,
    meta: dict[str, Any] | None = None,
) -> ModerationAction:
    entry = ModerationAction(
        chat_id=chat.id,
        target_user_id=target.id if target else None,
        actor_user_id=actor.id if actor else None,
        action=action,
        reason_code=reason_code,
        reason_text=reason_text,
        source=source,
        until=until,
        telegram_message_id=telegram_message_id,
        meta=meta or {},
    )
    session.add(entry)
    await session.flush()
    return entry


async def delete_message_safe(bot: Bot, tg_chat_id: int, message_id: int) -> bool:
    try:
        await bot.delete_message(tg_chat_id, message_id)
        return True
    except TelegramAPIError:
        return False


async def restrict_member(
    bot: Bot,
    tg_chat_id: int,
    tg_user_id: int,
    until: datetime | None,
) -> bool:
    try:
        await bot.restrict_chat_member(
            tg_chat_id,
            tg_user_id,
            permissions=MUTED,
            until_date=as_aware_utc(until) if until else None,
        )
        return True
    except TelegramAPIError:
        return False


async def unrestrict_member(bot: Bot, tg_chat_id: int, tg_user_id: int) -> bool:
    try:
        await bot.restrict_chat_member(tg_chat_id, tg_user_id, permissions=EVERYTHING)
        return True
    except TelegramAPIError:
        return False


async def ban_member(
    bot: Bot,
    tg_chat_id: int,
    tg_user_id: int,
    *,
    revoke: bool = False,
    until: datetime | None = None,
) -> bool:
    try:
        await bot.ban_chat_member(
            tg_chat_id,
            tg_user_id,
            revoke_messages=revoke,
            until_date=as_aware_utc(until) if until else None,
        )
        return True
    except TelegramAPIError:
        return False


async def unban_member(bot: Bot, tg_chat_id: int, tg_user_id: int) -> bool:
    try:
        await bot.unban_chat_member(tg_chat_id, tg_user_id, only_if_banned=True)
        return True
    except TelegramAPIError:
        return False


async def notify_user(bot: Bot, tg_user_id: int, text: str) -> bool:
    try:
        await bot.send_message(tg_user_id, text, disable_web_page_preview=True)
        return True
    except TelegramAPIError:
        return False


async def mute(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    target: User,
    member: ChatMember,
    *,
    minutes: int,
    reason: str = "",
    actor: User | None = None,
    source: str = "manual",
    message_id: int | None = None,
    notify: bool = True,
) -> dict:
    until = now_utc() + timedelta(minutes=max(1, minutes))
    ok = await restrict_member(bot, chat.tg_id, target.tg_id, until)
    if ok:
        member.muted_until = until
        await record_action(
            session,
            chat,
            action="mute",
            target=target,
            actor=actor,
            reason_text=reason,
            source=source,
            until=until,
            telegram_message_id=message_id,
            meta={"minutes": minutes},
        )
        if notify:
            await notify_user(
                bot,
                target.tg_id,
                f"В чате «{chat.title}» вы получили мут на {format_duration(minutes * 60)}."
                + (f"\nПричина: {reason}" if reason else ""),
            )
    return {"ok": ok, "until": until, "minutes": minutes}


async def unmute(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    target: User,
    member: ChatMember,
    *,
    reason: str = "",
    actor: User | None = None,
    message_id: int | None = None,
) -> dict:
    ok = await unrestrict_member(bot, chat.tg_id, target.tg_id)
    if ok:
        member.muted_until = None
        await record_action(
            session,
            chat,
            action="unmute",
            target=target,
            actor=actor,
            reason_text=reason,
            source="manual",
            telegram_message_id=message_id,
        )
    return {"ok": ok}


async def ban(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    target: User,
    member: ChatMember,
    *,
    reason: str = "",
    actor: User | None = None,
    source: str = "manual",
    message_id: int | None = None,
    revoke: bool = False,
    minutes: int | None = None,
) -> dict:
    until = now_utc() + timedelta(minutes=max(1, minutes)) if minutes else None
    ok = await ban_member(bot, chat.tg_id, target.tg_id, revoke=revoke, until=until)
    if ok:
        member.status = "kicked"
        await record_action(
            session,
            chat,
            action="ban",
            target=target,
            actor=actor,
            reason_text=reason,
            source=source,
            until=until,
            telegram_message_id=message_id,
            meta={"minutes": minutes} if minutes else {},
        )
    return {"ok": ok, "until": until}


async def unban(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    target: User,
    member: ChatMember | None,
    *,
    reason: str = "",
    actor: User | None = None,
    message_id: int | None = None,
) -> dict:
    ok = await unban_member(bot, chat.tg_id, target.tg_id)
    if ok:
        if member:
            member.status = "member"
        await record_action(
            session,
            chat,
            action="unban",
            target=target,
            actor=actor,
            reason_text=reason,
            telegram_message_id=message_id,
        )
    return {"ok": ok}


async def kick(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    target: User,
    member: ChatMember,
    *,
    reason: str = "",
    actor: User | None = None,
    source: str = "manual",
    message_id: int | None = None,
) -> dict:
    banned = await ban_member(bot, chat.tg_id, target.tg_id)
    unbanned = await unban_member(bot, chat.tg_id, target.tg_id) if banned else False
    if banned:
        member.status = "left"
        await record_action(
            session,
            chat,
            action="kick",
            target=target,
            actor=actor,
            reason_text=reason,
            source=source,
            telegram_message_id=message_id,
        )
    return {"ok": banned and unbanned}


async def warn(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    target: User,
    member: ChatMember,
    *,
    reason: str = "",
    actor: User | None = None,
    source: str = "manual",
    message_id: int | None = None,
) -> dict:
    cfg = merged_config(settings, "restrictions")
    member.warnings_count += 1
    await record_action(
        session,
        chat,
        action="warn",
        target=target,
        actor=actor,
        reason_text=reason,
        source=source,
        telegram_message_id=message_id,
        meta={"warnings": member.warnings_count},
    )
    escalation: dict | None = None
    if member.warnings_count >= cfg.warn_limit:
        if cfg.warn_action == "kick":
            escalation = await kick(
                bot,
                session,
                chat,
                target,
                member,
                reason=f"Достигнут лимит предупреждений ({cfg.warn_limit})",
                actor=actor,
                source=source,
                message_id=message_id,
            )
        else:
            escalation = await mute(
                bot,
                session,
                chat,
                target,
                member,
                minutes=cfg.warn_mute_minutes,
                reason=f"Достигнут лимит предупреждений ({cfg.warn_limit})",
                actor=actor,
                source=source,
                message_id=message_id,
            )
    return {
        "ok": True,
        "warnings": member.warnings_count,
        "limit": cfg.warn_limit,
        "escalation": escalation,
    }


async def find_target(
    session: AsyncSession, chat_id: int, tg_user_id: int
) -> tuple[User | None, ChatMember | None]:
    from sqlalchemy import select

    user = (await session.execute(select(User).where(User.tg_id == int(tg_user_id)))).scalar_one_or_none()
    if user is None:
        return None, None
    member = await get_member_by_tg(session, chat_id, tg_user_id)
    return user, member
