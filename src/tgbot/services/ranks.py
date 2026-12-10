from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import ActivityDaily, ChatMember, Rank, User
from tgbot.domain.defaults import DEFAULT_RANKS


async def seed_ranks(session: AsyncSession, chat_id: int) -> list[Rank]:
    existing = await session.execute(select(Rank).where(Rank.chat_id == chat_id))
    ranks = list(existing.scalars())
    if ranks:
        return ranks
    for item in DEFAULT_RANKS:
        session.add(
            Rank(
                chat_id=chat_id,
                name=item["name"],
                emoji=item["emoji"],
                min_points=item["min_points"],
                sort_order=item["sort_order"],
                permissions=item["permissions"],
                is_default=True,
            )
        )
    await session.flush()
    result = await session.execute(
        select(Rank).where(Rank.chat_id == chat_id).order_by(Rank.sort_order.asc())
    )
    return list(result.scalars())


async def all_ranks(session: AsyncSession, chat_id: int) -> list[Rank]:
    result = await session.execute(
        select(Rank).where(Rank.chat_id == chat_id).order_by(Rank.sort_order.asc())
    )
    return list(result.scalars())


async def rank_for_points(session: AsyncSession, chat_id: int, points: int) -> Rank | None:
    result = await session.execute(
        select(Rank)
        .where(Rank.chat_id == chat_id, Rank.min_points <= points)
        .order_by(Rank.min_points.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def sync_rank(
    session: AsyncSession,
    chat_id: int,
    member: ChatMember,
    *,
    force: bool = False,
) -> tuple[Rank | None, Rank | None]:
    if member.manual_rank and not force:
        current = await session.get(Rank, member.rank_id) if member.rank_id else None
        return current, current
    old = await session.get(Rank, member.rank_id) if member.rank_id else None
    new = await rank_for_points(session, chat_id, member.points)
    if new is None:
        return old, old
    if old is None or old.id != new.id:
        member.rank_id = new.id
        await session.flush()
        return old, new
    return old, new


async def top_members(
    session: AsyncSession,
    chat_id: int,
    *,
    limit: int = 10,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[dict[str, Any]]:
    if since or until:
        period_stmt = (
            select(User, func.sum(ActivityDaily.messages).label("score"))
            .join(ActivityDaily, ActivityDaily.user_id == User.id)
            .where(ActivityDaily.chat_id == chat_id)
        )
        if since:
            period_stmt = period_stmt.where(ActivityDaily.day >= since.date())
        if until:
            period_stmt = period_stmt.where(ActivityDaily.day <= until.date())
        period_stmt = (
            period_stmt.group_by(User.id).order_by(func.sum(ActivityDaily.messages).desc()).limit(limit)
        )
        rows = (await session.execute(period_stmt)).all()
        return [
            {
                "user": user,
                "score": int(score or 0),
            }
            for user, score in rows
        ]

    points_stmt = (
        select(User, ChatMember.points, ChatMember.rank_id, ChatMember.reputation)
        .join(ChatMember, ChatMember.user_id == User.id)
        .where(ChatMember.chat_id == chat_id, ChatMember.is_bot.is_(False))
        .order_by(ChatMember.points.desc())
        .limit(limit)
    )
    point_rows = (await session.execute(points_stmt)).all()
    result: list[dict[str, Any]] = []
    for user, points, rank_id, reputation in point_rows:
        rank = await session.get(Rank, rank_id) if rank_id else None
        result.append({"user": user, "score": points, "rank": rank, "reputation": reputation})
    return result


def rank_label(rank: Rank | None) -> str:
    if rank is None:
        return "—"
    return f"{rank.emoji} {rank.name}".strip()


async def counts_by_rank(session: AsyncSession, chat_id: int) -> dict[int, int]:
    result = await session.execute(
        select(ChatMember.rank_id, func.count(ChatMember.id))
        .where(ChatMember.chat_id == chat_id, ChatMember.rank_id.is_not(None))
        .group_by(ChatMember.rank_id)
    )
    return {int(rank_id): int(count) for rank_id, count in result.all() if rank_id}


async def recalculate_all(session: AsyncSession, chat_id: int) -> int:
    result = await session.execute(
        select(ChatMember).where(ChatMember.chat_id == chat_id, ChatMember.manual_rank.is_(False))
    )
    changed = 0
    for member in result.scalars():
        old, new = await sync_rank(session, chat_id, member)
        if old and new and old.id != new.id:
            changed += 1
    return changed
