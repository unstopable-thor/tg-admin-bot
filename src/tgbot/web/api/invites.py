from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from tgbot.db.models import InviteTarget, Job
from tgbot.services import jobs
from tgbot.utils.time import day_bounds_utc, now_utc
from tgbot.web.api.deps import ChatDep, CtxDep, DbDep, UserDep
from tgbot.web.auth import require_csrf

router = APIRouter(tags=["invites"])

USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")


class InviteBody(BaseModel):
    usernames: list[str] = Field(default_factory=list, max_length=500)


def normalize_usernames(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        value = (raw or "").strip()
        if not value:
            continue
        value = value.replace("https://t.me/", "").replace("http://t.me/", "").replace("t.me/", "")
        value = value.split("?")[0].split("/")[0].strip().lstrip("@")
        if not USERNAME_RE.match(value):
            continue
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


@router.post("/chats/{chat_id}/invite-jobs", dependencies=[Depends(require_csrf)])
async def create_invite_job(
    chat: ChatDep, body: InviteBody, session: DbDep, ctx: CtxDep, user: UserDep
) -> dict:
    if not ctx.settings.userbot_configured:
        raise HTTPException(status_code=503, detail="Userbot не настроен: нужны TELEGRAM_API_ID/HASH")
    usernames = normalize_usernames(body.usernames)
    if not usernames:
        raise HTTPException(status_code=422, detail="Не найдено корректных username")
    if not ctx.userbot.available:
        raise HTTPException(status_code=503, detail="Userbot не подключён. Войдите в аккаунт в настройках.")
    job = await jobs.create_job(
        session,
        job_type="invite_list",
        chat_id=chat.id,
        created_by_id=user.id,
        payload={"count": len(usernames)},
    )
    for username in usernames:
        session.add(
            InviteTarget(
                job_id=job.id,
                chat_id=chat.id,
                raw_value=username,
                username=username,
                status="pending",
            )
        )
    await session.flush()
    start, _ = day_bounds_utc(now_utc().date(), "UTC")
    invited_today = (
        await session.execute(
            select(func.count(InviteTarget.id)).where(
                InviteTarget.chat_id == chat.id,
                InviteTarget.status == "invited",
                InviteTarget.invited_at >= start,
            )
        )
    ).scalar_one()
    return {
        "job_id": job.id,
        "count": len(usernames),
        "daily_limit": ctx.settings.invite_daily_limit,
        "invited_today": int(invited_today or 0),
    }


@router.get("/chats/{chat_id}/invite-jobs")
async def list_invite_jobs(chat: ChatDep, session: DbDep) -> list[dict]:
    rows = (
        await session.execute(
            select(Job)
            .where(Job.chat_id == chat.id, Job.type == "invite_list")
            .order_by(Job.created_at.desc())
            .limit(30)
        )
    ).scalars()
    return [
        {
            "id": job.id,
            "status": job.status,
            "progress": job.progress,
            "total": job.total,
            "error": job.error,
            "created_at": job.created_at.isoformat(),
        }
        for job in rows
    ]


@router.get("/invite-jobs/{job_id}")
async def get_invite_job(job_id: int, session: DbDep, user: UserDep) -> dict:
    job = await session.get(Job, job_id)
    if job is None or job.type != "invite_list":
        raise HTTPException(status_code=404, detail="Задача не найдена")
    targets = list(
        (
            await session.execute(
                select(InviteTarget).where(InviteTarget.job_id == job.id).order_by(InviteTarget.id.asc())
            )
        ).scalars()
    )
    return {
        "id": job.id,
        "status": job.status,
        "progress": job.progress,
        "total": job.total,
        "error": job.error,
        "targets": [
            {
                "id": target.id,
                "username": target.username or target.raw_value,
                "tg_user_id": target.tg_user_id,
                "status": target.status,
                "error": target.error,
                "invited_at": target.invited_at.isoformat() if target.invited_at else None,
            }
            for target in targets
        ],
    }


@router.post("/invite-jobs/{job_id}/retry", dependencies=[Depends(require_csrf)])
async def retry_invite_job(job_id: int, session: DbDep, ctx: CtxDep, user: UserDep) -> dict:
    job = await session.get(Job, job_id)
    if job is None or job.type != "invite_list":
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if not ctx.userbot.available:
        raise HTTPException(status_code=503, detail="Userbot не подключён")
    targets = list(
        (
            await session.execute(
                select(InviteTarget).where(
                    InviteTarget.job_id == job.id,
                    InviteTarget.status.in_(["failed", "retry", "privacy"]),
                )
            )
        ).scalars()
    )
    for target in targets:
        target.status = "pending"
        target.error = None
    job.status = "retry"
    job.error = None
    job.attempts = 0
    job.run_after = now_utc()
    return {"ok": True, "count": len(targets)}
