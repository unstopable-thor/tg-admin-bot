from __future__ import annotations

import csv
import io
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import (
    Chat,
    ChatAdmin,
    ChatMember,
    ChatSettings,
    PostTarget,
    Rank,
    ScheduledPost,
    User,
)
from tgbot.schemas.settings import ChatSettingsPatch
from tgbot.services import activity, jobs, moderation, permissions, tagging
from tgbot.services.common import (
    get_chat_settings,
    merged_config,
    serialize_settings,
    update_settings,
)
from tgbot.services.userbot import UserbotUnavailable
from tgbot.utils.time import now_utc
from tgbot.web.api.deps import ChatDep, CtxDep, DbDep, SettingsDep, UserDep
from tgbot.web.auth import require_csrf

router = APIRouter(tags=["chats"])


class MemberPatch(BaseModel):
    rank_id: int | None = None
    is_whitelisted: bool | None = None
    is_trusted: bool | None = None
    custom_title: str | None = Field(default=None, max_length=64)
    manual_rank: bool | None = None


class BulkRequest(BaseModel):
    action: str
    user_ids: list[int]
    reason: str = ""
    minutes: int = 60


def chat_public(chat: Chat, *, settings: ChatSettings | None = None, counts: dict | None = None) -> dict:
    data = {
        "id": chat.id,
        "tg_id": chat.tg_id,
        "type": chat.type,
        "title": chat.title,
        "username": chat.username,
        "is_active": chat.is_active,
        "member_count": chat.member_count,
        "bot_is_admin": chat.bot_is_admin,
        "bot_rights": chat.bot_rights or {},
        "last_synced_at": chat.last_synced_at.isoformat() if chat.last_synced_at else None,
        "created_at": chat.created_at.isoformat(),
        "counts": counts or {},
    }
    if settings is not None:
        data["locale"] = settings.locale
        data["timezone"] = settings.timezone
    return data


async def _counts(session: AsyncSession, chat_id: int, settings: ChatSettings) -> dict:
    members = (
        await session.execute(
            select(func.count(ChatMember.id)).where(
                ChatMember.chat_id == chat_id, ChatMember.is_bot.is_(False)
            )
        )
    ).scalar_one()
    active_days = merged_config(settings, "inactivity").active_days
    today = await activity.activity_totals(session, chat_id, days=1)
    active = (
        await session.execute(
            select(func.count(ChatMember.id)).where(
                ChatMember.chat_id == chat_id,
                ChatMember.is_bot.is_(False),
                ChatMember.last_activity_at >= now_utc() - timedelta(days=active_days),
            )
        )
    ).scalar_one()
    selected = (
        await session.execute(
            select(func.count(tagging.TagSelection.user_id)).where(tagging.TagSelection.chat_id == chat_id)
        )
    ).scalar_one()
    scheduled = (
        await session.execute(
            select(func.count(ScheduledPost.id))
            .join(PostTarget, PostTarget.post_id == ScheduledPost.id)
            .where(PostTarget.chat_id == chat_id, ScheduledPost.status == "scheduled")
        )
    ).scalar_one()
    return {
        "members": int(members or 0),
        "active": int(active or 0),
        "messages_today": today["messages"],
        "active_today": today["active_users"],
        "selected": int(selected or 0),
        "scheduled_posts": int(scheduled or 0),
    }


@router.get("/chats")
async def list_chats(session: DbDep, user: UserDep) -> list[dict]:
    if user.role == "owner":
        chats = list(
            (
                await session.execute(
                    select(Chat).where(Chat.type != "private").order_by(Chat.created_at.asc())
                )
            ).scalars()
        )
    else:
        assigned = (
            await session.execute(select(ChatAdmin.chat_id).where(ChatAdmin.web_user_id == user.id))
        ).scalars()
        ids = list(assigned)
        if not ids:
            return []
        chats = list(
            (
                await session.execute(select(Chat).where(Chat.id.in_(ids)).order_by(Chat.created_at.asc()))
            ).scalars()
        )
    result = []
    for chat in chats:
        settings = await get_chat_settings(session, chat.id)
        result.append(chat_public(chat, settings=settings, counts=await _counts(session, chat.id, settings)))
    return result


@router.get("/chats/{chat_id}")
async def get_chat(chat: ChatDep, session: DbDep) -> dict:
    settings = await get_chat_settings(session, chat.id)
    data = chat_public(chat, settings=settings, counts=await _counts(session, chat.id, settings))
    data["settings"] = serialize_settings(settings)
    return data


@router.patch("/chats/{chat_id}/settings", dependencies=[Depends(require_csrf)])
async def patch_settings(
    chat: ChatDep,
    body: ChatSettingsPatch,
    session: DbDep,
    user: UserDep,
    request: Request,
) -> dict:
    from tgbot.web.auth import check_chat_access

    await check_chat_access(session, user, chat, write=True)
    try:
        settings = await update_settings(
            session,
            chat,
            body,
            actor_id=str(user.id),
            ip=request.client.host if request.client else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return serialize_settings(settings)


@router.get("/chats/{chat_id}/stats")
async def chat_stats(chat: ChatDep, session: DbDep) -> dict:
    settings = await get_chat_settings(session, chat.id)
    counts = await _counts(session, chat.id, settings)
    series = await activity.activity_series(session, chat.id, days=30, tz_name=settings.timezone)
    heatmap = await activity.hourly_heatmap(session, chat.id, days=30, tz_name=settings.timezone)
    return {
        "chat": chat_public(chat, settings=settings, counts=counts),
        "activity": series,
        "heatmap": heatmap,
    }


@router.get("/chats/{chat_id}/onboarding")
async def onboarding(chat: ChatDep, session: DbDep, ctx: CtxDep) -> dict:
    settings = await get_chat_settings(session, chat.id)
    rights = chat.bot_rights or {}
    from tgbot.services.welcome import onboarding_checklist

    return {
        "chat": chat_public(chat, settings=settings),
        "checklist": onboarding_checklist(settings, rights),
        "bot_is_admin": chat.bot_is_admin,
        "userbot": await ctx.userbot.status(session),
    }


@router.post("/chats/{chat_id}/refresh", dependencies=[Depends(require_csrf)])
async def refresh_chat(chat: ChatDep, session: DbDep, ctx: CtxDep) -> dict:
    """Refresh bot admin rights without requiring a userbot."""
    if ctx.bot is None:
        raise HTTPException(status_code=503, detail="Бот не запущен")
    chat.bot_is_admin, chat.bot_rights = await permissions.bot_chat_admin(ctx.bot, chat.tg_id)
    try:
        chat.member_count = await ctx.bot.get_chat_member_count(chat.tg_id)
    except Exception:  # noqa: BLE001 - optional metric
        pass
    chat.last_synced_at = now_utc()
    await session.flush()
    settings = await get_chat_settings(session, chat.id)
    return chat_public(chat, settings=settings, counts=await _counts(session, chat.id, settings))


@router.post("/chats/{chat_id}/sync", dependencies=[Depends(require_csrf)])
async def sync_members(chat: ChatDep, session: DbDep, ctx: CtxDep) -> dict:
    if not ctx.userbot.available:
        raise HTTPException(status_code=503, detail="Userbot не подключён")
    try:
        result = await ctx.userbot.sync_participants(session, chat)
    except UserbotUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Синхронизация не удалась: {exc}") from exc
    if ctx.bot is not None:
        is_admin, rights = await permissions.bot_chat_admin(ctx.bot, chat.tg_id)
        chat.bot_is_admin = is_admin
        chat.bot_rights = rights
    return result


@router.post("/chats/{chat_id}/backfill", dependencies=[Depends(require_csrf)])
async def backfill(chat: ChatDep, session: DbDep, ctx: CtxDep, user: UserDep) -> dict:
    if not ctx.userbot.available:
        raise HTTPException(status_code=503, detail="Userbot не подключён")
    job = await jobs.create_job(
        session,
        job_type="backfill",
        chat_id=chat.id,
        created_by_id=user.id,
        payload={"days": 14, "messages_limit": 5000},
    )
    return {"job_id": job.id}


@router.get("/chats/{chat_id}/members")
async def list_members(
    chat: ChatDep,
    session: DbDep,
    q: str | None = None,
    rank_id: int | None = None,
    status: str | None = None,
    activity_filter: str | None = Query(default=None, alias="activity"),
    page: int = 1,
    limit: int = 50,
) -> dict:
    settings = await get_chat_settings(session, chat.id)
    cfg = merged_config(settings, "inactivity")
    stmt = (
        select(ChatMember, User, Rank)
        .join(User, User.id == ChatMember.user_id)
        .outerjoin(Rank, Rank.id == ChatMember.rank_id)
        .where(ChatMember.chat_id == chat.id, ChatMember.is_bot.is_(False))
    )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                User.username.ilike(like),
                User.first_name.ilike(like),
                User.last_name.ilike(like),
            )
        )
    if rank_id is not None:
        stmt = stmt.where(ChatMember.rank_id == rank_id)
    if status:
        stmt = stmt.where(ChatMember.status == status)
    if activity_filter == "active":
        stmt = stmt.where(ChatMember.last_activity_at >= now_utc() - timedelta(days=cfg.active_days))
    elif activity_filter == "inactive":
        stmt = stmt.where(
            or_(
                ChatMember.last_activity_at.is_(None),
                ChatMember.last_activity_at < now_utc() - timedelta(days=cfg.active_days),
            )
        )
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    page = max(1, page)
    limit = max(1, min(limit, 200))
    rows = (
        await session.execute(
            stmt.order_by(ChatMember.points.desc(), ChatMember.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()
    items = []
    for member, user, rank in rows:
        items.append(
            {
                "id": member.id,
                "user_id": member.user_id,
                "tg_id": user.tg_id,
                "username": user.username,
                "display_name": user.display_name,
                "status": member.status,
                "rank_id": member.rank_id,
                "rank": f"{rank.emoji} {rank.name}".strip() if rank else None,
                "points": member.points,
                "reputation": member.reputation,
                "messages_count": member.messages_count,
                "warnings_count": member.warnings_count,
                "custom_title": member.custom_title,
                "last_activity_at": member.last_activity_at.isoformat() if member.last_activity_at else None,
                "joined_at": member.joined_at.isoformat() if member.joined_at else None,
                "is_whitelisted": member.is_whitelisted,
                "is_trusted": member.is_trusted,
                "manual_rank": member.manual_rank,
            }
        )
    return {"items": items, "total": int(total or 0), "page": page, "limit": limit}


@router.patch("/members/{member_id}", dependencies=[Depends(require_csrf)])
async def patch_member(member_id: int, body: MemberPatch, session: DbDep, user: UserDep) -> dict:
    member = await session.get(ChatMember, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Участник не найден")
    chat = await session.get(Chat, member.chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="Чат не найден")
    from tgbot.web.auth import check_chat_access

    await check_chat_access(session, user, chat, write=True)
    data = body.model_dump(exclude_unset=True)
    if "rank_id" in data:
        if data["rank_id"] is not None:
            rank = await session.get(Rank, data["rank_id"])
            if rank is None or rank.chat_id != chat.id:
                raise HTTPException(status_code=422, detail="Ранг не принадлежит чату")
        member.rank_id = data["rank_id"]
        member.manual_rank = data.get("manual_rank", True)
    if "is_whitelisted" in data:
        member.is_whitelisted = bool(data["is_whitelisted"])
    if "is_trusted" in data:
        member.is_trusted = bool(data["is_trusted"])
    if "custom_title" in data:
        member.custom_title = data["custom_title"]
    if "manual_rank" in data:
        member.manual_rank = bool(data["manual_rank"])
    return {"ok": True}


@router.post("/chats/{chat_id}/members/bulk", dependencies=[Depends(require_csrf)])
async def bulk_members(
    chat: ChatDep,
    body: BulkRequest,
    session: DbDep,
    ctx: CtxDep,
    user: UserDep,
    app_settings: SettingsDep,
) -> dict:
    if ctx.bot is None:
        raise HTTPException(status_code=503, detail="Бот не запущен")
    from tgbot.web.auth import check_chat_access

    await check_chat_access(session, user, chat, write=True)
    settings = await get_chat_settings(session, chat.id)
    done = 0
    errors: list[str] = []
    for member_id in body.user_ids:
        member = await session.get(ChatMember, member_id)
        if member is None or member.chat_id != chat.id:
            continue
        target = await session.get(User, member.user_id)
        if target is None:
            continue
        if await permissions.target_is_protected(
            ctx.bot, app_settings, session, chat.id, chat.tg_id, target.tg_id
        ):
            errors.append(f"{target.display_name}: защищён")
            continue
        result: dict[str, Any]
        if body.action == "warn":
            result = await moderation.warn(
                ctx.bot, session, chat, settings, target, member, reason=body.reason, source="manual"
            )
        elif body.action == "mute":
            result = await moderation.mute(
                ctx.bot, session, chat, target, member, minutes=body.minutes, reason=body.reason
            )
        elif body.action == "unmute":
            result = await moderation.unmute(ctx.bot, session, chat, target, member)
        elif body.action == "ban":
            result = await moderation.ban(ctx.bot, session, chat, target, member, reason=body.reason)
        elif body.action == "unban":
            result = await moderation.unban(ctx.bot, session, chat, target, member)
        elif body.action == "whitelist":
            member.is_whitelisted = True
            result = {"ok": True}
        elif body.action == "unwhitelist":
            member.is_whitelisted = False
            result = {"ok": True}
        else:
            raise HTTPException(status_code=422, detail="Неизвестное действие")
        if result.get("ok"):
            done += 1
        else:
            errors.append(target.display_name)
    return {"ok": True, "done": done, "errors": errors}


@router.get("/chats/{chat_id}/members/export")
async def export_members(chat: ChatDep, session: DbDep, user: UserDep) -> StreamingResponse:
    from tgbot.web.auth import check_chat_access

    await check_chat_access(session, user, chat, write=False)
    rows = (
        await session.execute(
            select(ChatMember, User, Rank)
            .join(User, User.id == ChatMember.user_id)
            .outerjoin(Rank, Rank.id == ChatMember.rank_id)
            .where(ChatMember.chat_id == chat.id)
            .order_by(ChatMember.points.desc())
        )
    ).all()
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(
        [
            "tg_id",
            "username",
            "name",
            "status",
            "rank",
            "points",
            "reputation",
            "messages",
            "warnings",
            "last_activity",
            "joined_at",
        ]
    )
    for member, target, rank in rows:
        writer.writerow(
            [
                target.tg_id,
                target.username or "",
                target.display_name,
                member.status,
                f"{rank.emoji} {rank.name}".strip() if rank else "",
                member.points,
                member.reputation,
                member.messages_count,
                member.warnings_count,
                member.last_activity_at.isoformat() if member.last_activity_at else "",
                member.joined_at.isoformat() if member.joined_at else "",
            ]
        )
    data = buffer.getvalue().encode("utf-8")
    return StreamingResponse(
        io.BytesIO(data),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="members_{chat.id}.csv"'},
    )
