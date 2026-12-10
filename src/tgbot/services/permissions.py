from __future__ import annotations

import time
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.models import ChatMember, User
from tgbot.services.common import get_member

_CACHE: dict[tuple[int, int], tuple[float, bool]] = {}
_CACHE_TTL = 60.0


async def is_chat_admin(bot: Bot, tg_chat_id: int, tg_user_id: int, *, use_cache: bool = True) -> bool:
    key = (int(tg_chat_id), int(tg_user_id))
    now = time.monotonic()
    if use_cache and key in _CACHE and now - _CACHE[key][0] < _CACHE_TTL:
        return _CACHE[key][1]
    try:
        member = await bot.get_chat_member(tg_chat_id, tg_user_id)
        result = member.status in {"creator", "administrator"}
    except TelegramAPIError:
        result = False
    _CACHE[key] = (now, result)
    return result


async def bot_chat_admin(bot: Bot, tg_chat_id: int) -> tuple[bool, dict[str, Any]]:
    try:
        member = await bot.get_chat_member(tg_chat_id, bot.id)
    except TelegramAPIError:
        return False, {}
    status = getattr(member, "status", "")
    if status not in {"administrator", "creator"}:
        return False, {}
    rights = {
        "delete_messages": bool(getattr(member, "can_delete_messages", False)),
        "restrict_members": bool(getattr(member, "can_restrict_members", False)),
        "invite_users": bool(getattr(member, "can_invite_users", False)),
        "pin_messages": bool(getattr(member, "can_pin_messages", False)),
        "post_messages": bool(getattr(member, "can_post_messages", status == "creator")),
        "manage_video_chats": bool(getattr(member, "can_manage_video_chats", False)),
        "promote_members": bool(getattr(member, "can_promote_members", False)),
    }
    return True, rights


async def is_owner(settings: Settings, tg_user_id: int | None) -> bool:
    return settings.is_owner(tg_user_id)


async def can_moderate(
    bot: Bot,
    settings: Settings,
    tg_chat_id: int,
    actor_tg_id: int,
) -> bool:
    if settings.is_owner(actor_tg_id):
        return True
    return await is_chat_admin(bot, tg_chat_id, actor_tg_id)


async def member_rank_permission(
    session: AsyncSession,
    chat_id: int,
    user_id: int,
    permission: str,
) -> bool:
    member = await get_member(session, chat_id, user_id)
    if member is None or member.rank_id is None:
        return False
    from tgbot.db.models import Rank

    rank = await session.get(Rank, member.rank_id)
    if rank is None:
        return False
    return bool((rank.permissions or {}).get(permission, False))


async def can_tag(
    bot: Bot,
    settings: Settings,
    session: AsyncSession,
    chat_id: int,
    tg_chat_id: int,
    actor: User,
) -> bool:
    if settings.is_owner(actor.tg_id):
        return True
    if await is_chat_admin(bot, tg_chat_id, actor.tg_id):
        return True
    return await member_rank_permission(session, chat_id, actor.id, "tag")


async def target_is_protected(
    bot: Bot,
    settings: Settings,
    session: AsyncSession,
    chat_id: int,
    tg_chat_id: int,
    target_tg_id: int,
) -> bool:
    if settings.is_owner(target_tg_id):
        return True
    if await is_chat_admin(bot, tg_chat_id, target_tg_id):
        return True
    member = await get_member_by_tg(session, chat_id, target_tg_id)
    return bool(member and (member.is_whitelisted or member.is_trusted))


async def get_member_by_tg(session: AsyncSession, chat_id: int, tg_user_id: int) -> ChatMember | None:
    result = await session.execute(
        select(ChatMember)
        .join(User, User.id == ChatMember.user_id)
        .where(ChatMember.chat_id == chat_id, User.tg_id == int(tg_user_id))
    )
    return result.scalar_one_or_none()


def clear_admin_cache() -> None:
    _CACHE.clear()
