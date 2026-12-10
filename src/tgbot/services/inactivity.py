from __future__ import annotations

from datetime import timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.base import utcnow
from tgbot.db.models import Chat, ChatMember, ChatSettings, User
from tgbot.services import moderation
from tgbot.services.common import merged_config
from tgbot.utils.mentions import mention_html
from tgbot.utils.time import now_utc


async def _admin_ids(bot: Bot, chat: Chat) -> set[int]:
    try:
        admins = await bot.get_chat_administrators(chat.tg_id)
        return {int(item.user.id) for item in admins}
    except TelegramAPIError:
        return set()


def _is_exempt(
    member: ChatMember,
    user: User,
    cfg,
    admin_ids: set[int],
) -> bool:
    if user.is_bot:
        return True
    if cfg.exempt_admins and int(user.tg_id) in admin_ids:
        return True
    if cfg.exempt_whitelist and (member.is_whitelisted or member.is_trusted):
        return True
    if cfg.exempt_ranks and member.rank_id in cfg.exempt_ranks:
        return True
    return False


async def sweep_chat(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    *,
    now=None,
    userbot=None,
) -> dict[str, int]:
    cfg = merged_config(settings, "inactivity")
    if not cfg.enabled:
        return {"warned": 0, "removed": 0}
    now = now or now_utc()
    warn_cutoff = now - timedelta(days=cfg.warn_after_days)
    remove_cutoff = now - timedelta(days=cfg.remove_after_days)
    grace_days = max(1, cfg.remove_after_days - cfg.warn_after_days)
    grace_before = now - timedelta(days=grace_days)
    admin_ids = await _admin_ids(bot, chat) if cfg.exempt_admins else set()
    warned = 0
    removed = 0

    warn_stmt = (
        select(ChatMember, User)
        .join(User, User.id == ChatMember.user_id)
        .where(
            ChatMember.chat_id == chat.id,
            ChatMember.is_bot.is_(False),
            ChatMember.status.in_(["member", "restricted"]),
            ChatMember.inactivity_warned_at.is_(None),
            ChatMember.joined_at < warn_cutoff,
            or_(ChatMember.last_activity_at.is_(None), ChatMember.last_activity_at < warn_cutoff),
        )
        .limit(200)
    )
    for member, user in (await session.execute(warn_stmt)).all():
        if _is_exempt(member, user, cfg, admin_ids):
            continue
        text = (
            f"Вы не проявляли активность в чате «{chat.title}» более {cfg.warn_after_days} дней. "
            f"Если не появитесь в течение {grace_days} дней, будете удалены из чата."
        )
        if cfg.dm:
            delivered = False
            if userbot is not None and getattr(userbot, "available", False):
                delivered = await userbot.send_dm(user.tg_id, text)
            if not delivered:
                await moderation.notify_user(bot, user.tg_id, text)
        if cfg.public_warning:
            try:
                await bot.send_message(
                    chat.tg_id,
                    f"{mention_html(user.tg_id, user.first_name)}, {text}",
                    parse_mode="HTML",
                )
            except TelegramAPIError:
                pass
        member.inactivity_warned_at = now
        await moderation.record_action(
            session,
            chat,
            action="inactivity_warn",
            target=user,
            reason_text=f"Нет активности {cfg.warn_after_days} дней",
            source="inactivity",
        )
        warned += 1

    remove_stmt = (
        select(ChatMember, User)
        .join(User, User.id == ChatMember.user_id)
        .where(
            ChatMember.chat_id == chat.id,
            ChatMember.is_bot.is_(False),
            ChatMember.status.in_(["member", "restricted"]),
            ChatMember.inactivity_warned_at.is_not(None),
            ChatMember.inactivity_warned_at < grace_before,
            or_(
                ChatMember.last_activity_at.is_(None) & (ChatMember.joined_at < remove_cutoff),
                ChatMember.last_activity_at < remove_cutoff,
            ),
        )
        .limit(200)
    )
    for member, user in (await session.execute(remove_stmt)).all():
        if _is_exempt(member, user, cfg, admin_ids):
            continue
        if cfg.action == "ban":
            result = await moderation.ban(
                bot,
                session,
                chat,
                user,
                member,
                reason=f"Нет активности {cfg.remove_after_days} дней",
                source="inactivity",
            )
        else:
            result = await moderation.kick(
                bot,
                session,
                chat,
                user,
                member,
                reason=f"Нет активности {cfg.remove_after_days} дней",
                source="inactivity",
            )
        if result.get("ok"):
            removed += 1
    await session.flush()
    return {"warned": warned, "removed": removed}


async def sweep_all(
    bot: Bot, session: AsyncSession, limit_chats: int = 50, *, userbot=None
) -> dict[str, int]:
    chats = (await session.execute(select(Chat).where(Chat.is_active.is_(True)).limit(limit_chats))).scalars()
    total = {"warned": 0, "removed": 0}
    for chat in chats:
        settings = await session.get(ChatSettings, chat.id)
        if settings is None:
            continue
        result = await sweep_chat(bot, session, chat, settings, userbot=userbot)
        total["warned"] += result["warned"]
        total["removed"] += result["removed"]
    return total


async def inactive_preview(
    session: AsyncSession,
    chat_id: int,
    settings: ChatSettings,
    *,
    now=None,
) -> list[dict]:
    cfg = merged_config(settings, "inactivity")
    now = now or utcnow()
    cutoff = now - timedelta(days=cfg.active_days)
    stmt = (
        select(ChatMember, User)
        .join(User, User.id == ChatMember.user_id)
        .where(
            ChatMember.chat_id == chat_id,
            ChatMember.is_bot.is_(False),
            ChatMember.status.in_(["member", "restricted"]),
            or_(ChatMember.last_activity_at.is_(None), ChatMember.last_activity_at < cutoff),
        )
        .order_by(ChatMember.last_activity_at.asc().nullsfirst())
        .limit(100)
    )
    rows = (await session.execute(stmt)).all()
    return [
        {
            "user": user,
            "member": member,
            "last_activity_at": member.last_activity_at,
            "warned_at": member.inactivity_warned_at,
        }
        for member, user in rows
    ]
