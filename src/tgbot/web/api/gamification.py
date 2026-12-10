from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from tgbot.db.models import (
    Achievement,
    Rank,
    Reward,
    RewardRedemption,
    Season,
    SeasonScore,
    User,
)
from tgbot.schemas.settings import ChatSettingsPatch
from tgbot.services import gamification, ranks, rewards
from tgbot.services.common import get_chat_settings, merged_config, update_settings
from tgbot.utils.time import as_naive_utc, now_utc
from tgbot.web.api.deps import ChatDep, DbDep, UserDep
from tgbot.web.auth import require_csrf

router = APIRouter(tags=["gamification"])


class RankBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    emoji: str = ""
    min_points: int = Field(default=0, ge=0)
    sort_order: int = 0
    permissions: dict[str, Any] = Field(default_factory=dict)


class RewardBody(BaseModel):
    title: str = Field(min_length=1, max_length=128)
    description: str = ""
    cost_points: int = Field(default=100, ge=0)
    kind: str = "title"
    payload: dict[str, Any] = Field(default_factory=dict)
    stock: int | None = None
    is_active: bool = True


class SeasonBody(BaseModel):
    name: str
    starts_at: str
    ends_at: str
    rewards: dict[str, Any] = Field(default_factory=dict)


class RedemptionBody(BaseModel):
    approved: bool


def _dt(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Некорректная дата") from exc
    return as_naive_utc(parsed)


@router.get("/chats/{chat_id}/gamification")
async def get_gamification(chat: ChatDep, session: DbDep) -> dict:
    settings = await get_chat_settings(session, chat.id)
    cfg = merged_config(settings, "gamification")
    ranks_rows = await ranks.all_ranks(session, chat.id)
    rewards_rows = await rewards.list_rewards(session, chat.id)
    seasons = list(
        (
            await session.execute(
                select(Season).where(Season.chat_id == chat.id).order_by(Season.id.desc()).limit(20)
            )
        ).scalars()
    )
    achievements = list(
        (await session.execute(select(Achievement).where(Achievement.is_active.is_(True)))).scalars()
    )
    return {
        "config": cfg.model_dump(mode="json"),
        "ranks": [
            {
                "id": rank.id,
                "name": rank.name,
                "emoji": rank.emoji,
                "min_points": rank.min_points,
                "sort_order": rank.sort_order,
                "permissions": rank.permissions or {},
            }
            for rank in ranks_rows
        ],
        "achievements": [
            {
                "id": item.id,
                "code": item.code,
                "name": item.name,
                "description": item.description,
                "icon": item.icon,
                "condition": item.condition,
                "points_reward": item.points_reward,
            }
            for item in achievements
        ],
        "rewards": [
            {
                "id": item.id,
                "title": item.title,
                "description": item.description,
                "cost_points": item.cost_points,
                "kind": item.kind,
                "payload": item.payload or {},
                "stock": item.stock,
                "is_active": item.is_active,
            }
            for item in rewards_rows
        ],
        "seasons": [
            {
                "id": season.id,
                "name": season.name,
                "starts_at": season.starts_at.isoformat(),
                "ends_at": season.ends_at.isoformat(),
                "status": season.status,
            }
            for season in seasons
        ],
    }


@router.patch("/chats/{chat_id}/gamification", dependencies=[Depends(require_csrf)])
async def patch_gamification(chat: ChatDep, body: dict[str, Any], session: DbDep, user: UserDep) -> dict:
    settings = await update_settings(
        session, chat, ChatSettingsPatch(gamification=body), actor_id=str(user.id)
    )
    return merged_config(settings, "gamification").model_dump(mode="json")


@router.get("/chats/{chat_id}/ranks")
async def list_ranks(chat: ChatDep, session: DbDep) -> list[dict]:
    rows = await ranks.all_ranks(session, chat.id)
    counts = await ranks.counts_by_rank(session, chat.id)
    return [
        {
            "id": rank.id,
            "name": rank.name,
            "emoji": rank.emoji,
            "min_points": rank.min_points,
            "sort_order": rank.sort_order,
            "permissions": rank.permissions or {},
            "members": counts.get(rank.id, 0),
        }
        for rank in rows
    ]


@router.post("/chats/{chat_id}/ranks", dependencies=[Depends(require_csrf)])
async def create_rank(chat: ChatDep, body: RankBody, session: DbDep) -> dict:
    rank = Rank(chat_id=chat.id, **body.model_dump())
    session.add(rank)
    await session.flush()
    return {"id": rank.id}


@router.patch("/ranks/{rank_id}", dependencies=[Depends(require_csrf)])
async def patch_rank(rank_id: int, body: RankBody, session: DbDep) -> dict:
    rank = await session.get(Rank, rank_id)
    if rank is None:
        raise HTTPException(status_code=404, detail="Ранг не найден")
    for key, value in body.model_dump().items():
        setattr(rank, key, value)
    return {"ok": True}


@router.delete("/ranks/{rank_id}", dependencies=[Depends(require_csrf)])
async def delete_rank(rank_id: int, session: DbDep) -> dict:
    rank = await session.get(Rank, rank_id)
    if rank is None:
        raise HTTPException(status_code=404, detail="Ранг не найден")
    await session.delete(rank)
    return {"ok": True}


@router.post("/chats/{chat_id}/ranks/reorder", dependencies=[Depends(require_csrf)])
async def reorder_ranks(chat: ChatDep, body: dict[str, list[int]], session: DbDep) -> dict:
    order = body.get("rank_ids", [])
    for index, rank_id in enumerate(order):
        rank = await session.get(Rank, rank_id)
        if rank is not None and rank.chat_id == chat.id:
            rank.sort_order = index
    return {"ok": True}


@router.post("/chats/{chat_id}/ranks/recalculate", dependencies=[Depends(require_csrf)])
async def recalculate_ranks(chat: ChatDep, session: DbDep) -> dict:
    changed = await ranks.recalculate_all(session, chat.id)
    return {"ok": True, "changed": changed}


@router.get("/chats/{chat_id}/leaderboard")
async def leaderboard(chat: ChatDep, session: DbDep, period: str = "all") -> dict:
    since = None
    if period == "day":
        from datetime import timedelta

        since = now_utc() - timedelta(days=1)
    elif period == "week":
        from datetime import timedelta

        since = now_utc() - timedelta(days=7)
    elif period == "month":
        from datetime import timedelta

        since = now_utc() - timedelta(days=30)
    rows = await ranks.top_members(session, chat.id, limit=50, since=since)
    return {
        "period": period,
        "items": [
            {
                "tg_id": row["user"].tg_id,
                "display_name": row["user"].display_name,
                "username": row["user"].username,
                "score": row["score"],
                "rank": row["rank"].name if row.get("rank") else None,
                "reputation": row.get("reputation", 0),
            }
            for row in rows
        ],
    }


@router.post("/chats/{chat_id}/rewards", dependencies=[Depends(require_csrf)])
async def create_reward(chat: ChatDep, body: RewardBody, session: DbDep) -> dict:
    reward = Reward(chat_id=chat.id, **body.model_dump())
    session.add(reward)
    await session.flush()
    return {"id": reward.id}


@router.patch("/rewards/{reward_id}", dependencies=[Depends(require_csrf)])
async def patch_reward(reward_id: int, body: RewardBody, session: DbDep) -> dict:
    reward = await session.get(Reward, reward_id)
    if reward is None:
        raise HTTPException(status_code=404, detail="Награда не найдена")
    for key, value in body.model_dump().items():
        setattr(reward, key, value)
    return {"ok": True}


@router.delete("/rewards/{reward_id}", dependencies=[Depends(require_csrf)])
async def delete_reward(reward_id: int, session: DbDep) -> dict:
    reward = await session.get(Reward, reward_id)
    if reward is None:
        raise HTTPException(status_code=404, detail="Награда не найдена")
    await session.delete(reward)
    return {"ok": True}


@router.get("/chats/{chat_id}/redemptions")
async def list_redemptions(chat: ChatDep, session: DbDep) -> list[dict]:
    rows = (
        await session.execute(
            select(RewardRedemption, Reward, User)
            .join(Reward, Reward.id == RewardRedemption.reward_id)
            .join(User, User.id == RewardRedemption.user_id)
            .where(RewardRedemption.chat_id == chat.id)
            .order_by(RewardRedemption.created_at.desc())
            .limit(100)
        )
    ).all()
    return [
        {
            "id": redemption.id,
            "reward": reward.title,
            "user": user.display_name,
            "tg_id": user.tg_id,
            "status": redemption.status,
            "points": redemption.points_spent,
            "created_at": redemption.created_at.isoformat(),
        }
        for redemption, reward, user in rows
    ]


@router.post("/redemptions/{redemption_id}", dependencies=[Depends(require_csrf)])
async def process_redemption(redemption_id: int, body: RedemptionBody, session: DbDep, user: UserDep) -> dict:
    redemption = await session.get(RewardRedemption, redemption_id)
    if redemption is None:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    result = await rewards.fulfill(session, redemption, approved=body.approved, actor_id=user.id)
    if not result["ok"]:
        raise HTTPException(status_code=422, detail=result["reason"])
    return result


@router.post("/chats/{chat_id}/seasons", dependencies=[Depends(require_csrf)])
async def create_season(chat: ChatDep, body: SeasonBody, session: DbDep) -> dict:
    starts = _dt(body.starts_at)
    ends = _dt(body.ends_at)
    if ends <= starts:
        raise HTTPException(status_code=422, detail="Дата окончания должна быть позже начала")
    season = Season(
        chat_id=chat.id,
        name=body.name,
        starts_at=starts,
        ends_at=ends,
        rewards=body.rewards,
        status="active",
    )
    session.add(season)
    await session.flush()
    return {"id": season.id}


@router.post("/seasons/{season_id}/close", dependencies=[Depends(require_csrf)])
async def close_season(season_id: int, session: DbDep) -> dict:
    season = await session.get(Season, season_id)
    if season is None:
        raise HTTPException(status_code=404, detail="Сезон не найден")
    winners = await gamification.close_season(session, season)
    return {
        "ok": True,
        "winners": [
            {
                "tg_id": winner["user"].tg_id,
                "name": winner["user"].display_name,
                "points": winner["points"],
                "place": winner["place"],
            }
            for winner in winners
        ],
    }


@router.get("/seasons/{season_id}/leaderboard")
async def season_leaderboard(season_id: int, session: DbDep) -> dict:
    rows = (
        await session.execute(
            select(SeasonScore, User)
            .join(User, User.id == SeasonScore.user_id)
            .where(SeasonScore.season_id == season_id)
            .order_by(SeasonScore.points.desc())
            .limit(100)
        )
    ).all()
    return {
        "items": [
            {
                "tg_id": user.tg_id,
                "display_name": user.display_name,
                "points": score.points,
            }
            for score, user in rows
        ]
    }
