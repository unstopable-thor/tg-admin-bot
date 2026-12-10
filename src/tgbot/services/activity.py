from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import ActivityDaily, Chat, ChatMember, ChatSettings, Message, User
from tgbot.services.gamification import ActivityResult, record_message_activity
from tgbot.utils.time import local_day, now_utc, to_tz


async def store_message(
    session: AsyncSession,
    chat: Chat,
    user: User,
    *,
    tg_message_id: int,
    text: str,
    media: dict | None = None,
    reply_to_tg_id: int | None = None,
) -> Message | None:
    existing = (
        await session.execute(
            select(Message).where(Message.chat_id == chat.id, Message.tg_message_id == tg_message_id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    message = Message(
        chat_id=chat.id,
        tg_message_id=tg_message_id,
        user_id=user.id,
        text=text or "",
        media=media or {},
        reply_to_tg_id=reply_to_tg_id,
    )
    session.add(message)
    return message


async def record_activity(
    session: AsyncSession,
    chat: Chat,
    user: User,
    member: ChatMember,
    settings: ChatSettings,
    *,
    tg_message_id: int,
    text: str,
    media: dict | None = None,
    reply_to_tg_id: int | None = None,
    at: datetime | None = None,
) -> ActivityResult:
    at = at or now_utc()
    await store_message(
        session,
        chat,
        user,
        tg_message_id=tg_message_id,
        text=text,
        media=media,
        reply_to_tg_id=reply_to_tg_id,
    )
    return await record_message_activity(
        session,
        chat,
        user,
        member,
        settings,
        text_length=len(text or ""),
        at=at,
    )


async def activity_series(
    session: AsyncSession,
    chat_id: int,
    *,
    days: int = 30,
    tz_name: str = "Europe/Moscow",
) -> list[dict]:
    today = local_day(now_utc(), tz_name)
    start = today - timedelta(days=days - 1)
    rows = (
        await session.execute(
            select(ActivityDaily.day, func.sum(ActivityDaily.messages))
            .where(ActivityDaily.chat_id == chat_id, ActivityDaily.day >= start)
            .group_by(ActivityDaily.day)
            .order_by(ActivityDaily.day.asc())
        )
    ).all()
    by_day = {day: int(count or 0) for day, count in rows}
    return [
        {
            "date": (start + timedelta(days=offset)).isoformat(),
            "messages": by_day.get(start + timedelta(days=offset), 0),
        }
        for offset in range(days)
    ]


async def hourly_heatmap(
    session: AsyncSession,
    chat_id: int,
    *,
    days: int = 30,
    tz_name: str = "Europe/Moscow",
) -> list[dict]:
    since = now_utc() - timedelta(days=days)
    rows = (
        await session.execute(
            select(Message.created_at).where(Message.chat_id == chat_id, Message.created_at >= since)
        )
    ).scalars()
    buckets: dict[tuple[int, int], int] = {}
    for created_at in rows:
        local = to_tz(created_at, tz_name)
        key = (local.weekday(), local.hour)
        buckets[key] = buckets.get(key, 0) + 1
    return [
        {"weekday": weekday, "hour": hour, "messages": buckets.get((weekday, hour), 0)}
        for weekday in range(7)
        for hour in range(24)
    ]


async def inactive_members(
    session: AsyncSession,
    chat_id: int,
    *,
    days: int,
    limit: int = 500,
    now: datetime | None = None,
) -> list[tuple[ChatMember, User]]:
    now = now or now_utc()
    cutoff = now - timedelta(days=days)
    stmt = (
        select(ChatMember, User)
        .join(User, User.id == ChatMember.user_id)
        .where(
            ChatMember.chat_id == chat_id,
            ChatMember.is_bot.is_(False),
            ChatMember.status.in_(["member", "restricted"]),
        )
        .where(
            (ChatMember.last_activity_at.is_(None) & (ChatMember.joined_at < cutoff))
            | (ChatMember.last_activity_at < cutoff)
        )
        .order_by(ChatMember.last_activity_at.asc().nullsfirst())
        .limit(limit)
    )
    return list((await session.execute(stmt)).all())


async def activity_totals(session: AsyncSession, chat_id: int, *, days: int = 1) -> dict:
    since = local_day(now_utc(), "UTC") - timedelta(days=days - 1)
    row = (
        await session.execute(
            select(func.sum(ActivityDaily.messages), func.count(func.distinct(ActivityDaily.user_id))).where(
                ActivityDaily.chat_id == chat_id, ActivityDaily.day >= since
            )
        )
    ).one()
    return {"messages": int(row[0] or 0), "active_users": int(row[1] or 0)}


async def member_activity(
    session: AsyncSession,
    chat_id: int,
    user_id: int,
    *,
    days: int = 30,
) -> list[dict]:
    since = local_day(now_utc(), "UTC") - timedelta(days=days - 1)
    rows = (
        await session.execute(
            select(ActivityDaily.day, ActivityDaily.messages)
            .where(
                ActivityDaily.chat_id == chat_id,
                ActivityDaily.user_id == user_id,
                ActivityDaily.day >= since,
            )
            .order_by(ActivityDaily.day.asc())
        )
    ).all()
    return [{"date": day.isoformat(), "messages": count} for day, count in rows]


async def purge_old_messages(session: AsyncSession, retention_days: int) -> int:
    cutoff = now_utc() - timedelta(days=retention_days)
    rows = (await session.execute(select(Message.id).where(Message.created_at < cutoff))).scalars()
    ids = list(rows)
    if not ids:
        return 0
    from sqlalchemy import delete

    await session.execute(delete(Message).where(Message.id.in_(ids)))
    return len(ids)


async def chat_activity_days(session: AsyncSession, chat_id: int) -> list[date]:
    rows = (
        await session.execute(
            select(ActivityDaily.day)
            .where(ActivityDaily.chat_id == chat_id)
            .group_by(ActivityDaily.day)
            .order_by(ActivityDaily.day.desc())
            .limit(90)
        )
    ).scalars()
    return list(rows)
