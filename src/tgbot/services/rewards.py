from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.base import utcnow
from tgbot.db.models import Chat, ChatMember, Reward, RewardRedemption, User


async def list_rewards(session: AsyncSession, chat_id: int | None) -> list[Reward]:
    stmt = select(Reward).where(Reward.is_active.is_(True))
    if chat_id is not None:
        stmt = stmt.where((Reward.chat_id == chat_id) | (Reward.chat_id.is_(None)))
    else:
        stmt = stmt.where(Reward.chat_id.is_(None))
    return list((await session.execute(stmt.order_by(Reward.cost_points.asc()))).scalars())


async def redeem(
    session: AsyncSession,
    chat: Chat,
    user: User,
    member: ChatMember,
    reward: Reward,
) -> dict:
    if not reward.is_active:
        return {"ok": False, "reason": "inactive"}
    if reward.stock is not None and reward.stock <= 0:
        return {"ok": False, "reason": "out_of_stock"}
    if member.points < reward.cost_points:
        return {"ok": False, "reason": "not_enough_points", "missing": reward.cost_points - member.points}
    member.points -= reward.cost_points
    if reward.stock is not None:
        reward.stock -= 1
    redemption = RewardRedemption(
        reward_id=reward.id,
        user_id=user.id,
        chat_id=chat.id,
        status="pending",
        points_spent=reward.cost_points,
    )
    session.add(redemption)
    await session.flush()
    return {"ok": True, "redemption": redemption, "points": member.points}


async def fulfill(
    session: AsyncSession,
    redemption: RewardRedemption,
    *,
    approved: bool,
    actor_id: int | None = None,
) -> dict:
    if redemption.status != "pending":
        return {"ok": False, "reason": "already_processed"}
    reward = await session.get(Reward, redemption.reward_id)
    if reward is None:
        return {"ok": False, "reason": "reward_not_found"}
    if not approved:
        redemption.status = "rejected"
        member = (
            await session.execute(
                select(ChatMember).where(
                    ChatMember.chat_id == redemption.chat_id,
                    ChatMember.user_id == redemption.user_id,
                )
            )
        ).scalar_one_or_none()
        if member is not None:
            member.points += redemption.points_spent
        if reward.stock is not None:
            reward.stock += 1
        await session.flush()
        return {"ok": True, "status": "rejected"}
    redemption.status = "fulfilled"
    redemption.fulfilled_at = utcnow()
    redemption.fulfilled_by = actor_id
    member = (
        await session.execute(
            select(ChatMember).where(
                ChatMember.chat_id == redemption.chat_id,
                ChatMember.user_id == redemption.user_id,
            )
        )
    ).scalar_one_or_none()
    if member is not None:
        if reward.kind == "title":
            member.custom_title = str((reward.payload or {}).get("title", reward.title))[:64]
        elif reward.kind == "rank":
            rank_name = str((reward.payload or {}).get("rank_name", ""))
            from tgbot.db.models import Rank

            rank = (
                await session.execute(
                    select(Rank).where(Rank.chat_id == redemption.chat_id, Rank.name == rank_name)
                )
            ).scalar_one_or_none()
            if rank is not None:
                member.rank_id = rank.id
                member.manual_rank = True
    await session.flush()
    return {"ok": True, "status": "fulfilled"}
