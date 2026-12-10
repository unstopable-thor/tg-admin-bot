from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from tgbot.db.models import User
from tgbot.services import activity, inactivity
from tgbot.services.common import get_chat_settings, merged_config
from tgbot.services.ranks import top_members
from tgbot.utils.time import now_utc
from tgbot.web.api.deps import ChatDep, DbDep

router = APIRouter(tags=["analytics"])


@router.get("/chats/{chat_id}/analytics")
async def analytics(chat: ChatDep, session: DbDep, days: int = Query(default=30, ge=1, le=365)) -> dict:
    settings = await get_chat_settings(session, chat.id)
    series = await activity.activity_series(session, chat.id, days=days, tz_name=settings.timezone)
    heatmap = await activity.hourly_heatmap(session, chat.id, days=days, tz_name=settings.timezone)
    totals = await activity.activity_totals(session, chat.id, days=days)
    top = await top_members(session, chat.id, limit=20, since=now_utc() - timedelta(days=days))
    return {
        "series": series,
        "heatmap": heatmap,
        "totals": totals,
        "top": [
            {
                "tg_id": row["user"].tg_id,
                "display_name": row["user"].display_name,
                "username": row["user"].username,
                "score": row["score"],
            }
            for row in top
        ],
    }


@router.get("/chats/{chat_id}/inactive")
async def inactive(chat: ChatDep, session: DbDep) -> dict:
    settings = await get_chat_settings(session, chat.id)
    cfg = merged_config(settings, "inactivity")
    rows = await inactivity.inactive_preview(session, chat.id, settings)
    return {
        "config": cfg.model_dump(),
        "items": [
            {
                "tg_id": item["user"].tg_id,
                "display_name": item["user"].display_name,
                "username": item["user"].username,
                "last_activity_at": item["member"].last_activity_at.isoformat()
                if item["member"].last_activity_at
                else None,
                "warned_at": item["member"].inactivity_warned_at.isoformat()
                if item["member"].inactivity_warned_at
                else None,
                "points": item["member"].points,
            }
            for item in rows[:100]
        ],
    }


@router.get("/chats/{chat_id}/top")
async def top(
    chat: ChatDep,
    session: DbDep,
    period: str = Query(default="all"),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict:
    since = None
    if period == "day":
        since = now_utc() - timedelta(days=1)
    elif period == "week":
        since = now_utc() - timedelta(days=7)
    elif period == "month":
        since = now_utc() - timedelta(days=30)
    rows = await top_members(session, chat.id, limit=limit, since=since)
    return {
        "period": period,
        "items": [
            {
                "tg_id": row["user"].tg_id,
                "display_name": row["user"].display_name,
                "username": row["user"].username,
                "score": row["score"],
                "reputation": row.get("reputation", 0),
            }
            for row in rows
        ],
    }


@router.get("/chats/{chat_id}/activity/export")
async def export_activity(chat: ChatDep, session: DbDep, days: int = Query(default=30, ge=1, le=365)) -> dict:
    rows = (
        await session.execute(
            select(User, func.sum(activity.ActivityDaily.messages))
            .join(activity.ActivityDaily, activity.ActivityDaily.user_id == User.id)
            .where(
                activity.ActivityDaily.chat_id == chat.id,
                activity.ActivityDaily.day >= (now_utc() - timedelta(days=days)).date(),
            )
            .group_by(User.id)
            .order_by(func.sum(activity.ActivityDaily.messages).desc())
        )
    ).all()
    return {
        "days": days,
        "items": [
            {"tg_id": user.tg_id, "display_name": user.display_name, "messages": int(count or 0)}
            for user, count in rows
        ],
    }
