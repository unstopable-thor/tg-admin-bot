from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from tgbot.db.models import Job, RandomDraw, TagSelection, User
from tgbot.services import jobs, randomizer, tagging
from tgbot.web.api.deps import ChatDep, DbDep, UserDep
from tgbot.web.auth import require_csrf

router = APIRouter(tags=["tagging"])


class SelectionRequest(BaseModel):
    user_ids: list[int] = Field(default_factory=list)


class TagRunRequest(BaseModel):
    audience: Literal["all", "active", "inactive", "selected"] = "all"
    text: str = ""
    user_ids: list[int] = Field(default_factory=list)


class RandomRequest(BaseModel):
    audience: Literal["all", "active", "inactive", "selected"] = "active"
    count: int = Field(default=1, ge=1, le=20)
    exclude_admins: bool = True


@router.get("/chats/{chat_id}/selection")
async def get_selection(chat: ChatDep, session: DbDep) -> dict:
    rows = (
        await session.execute(
            select(User)
            .join(TagSelection, TagSelection.user_id == User.id)
            .where(TagSelection.chat_id == chat.id)
            .order_by(User.first_name.asc())
        )
    ).scalars()
    users = list(rows)
    return {
        "count": len(users),
        "items": [
            {
                "id": user.id,
                "tg_id": user.tg_id,
                "display_name": user.display_name,
                "username": user.username,
            }
            for user in users
        ],
    }


@router.put("/chats/{chat_id}/selection", dependencies=[Depends(require_csrf)])
async def put_selection(chat: ChatDep, body: SelectionRequest, session: DbDep, user: UserDep) -> dict:
    valid = (
        list((await session.execute(select(User.id).where(User.id.in_(body.user_ids)))).scalars())
        if body.user_ids
        else []
    )
    await tagging.set_selection(session, chat.id, valid, selected_by_user_id=user.id)
    return {"ok": True, "count": len(valid)}


@router.get("/chats/{chat_id}/audience-count")
async def audience_count(chat: ChatDep, session: DbDep, audience: str = "all") -> dict:
    from tgbot.services.common import get_chat_settings

    settings = await get_chat_settings(session, chat.id)
    count = await tagging.audience_count(session, chat.id, audience, settings)  # type: ignore[arg-type]
    return {"audience": audience, "count": count}


@router.post("/chats/{chat_id}/tag-runs", dependencies=[Depends(require_csrf)])
async def create_tag_run(chat: ChatDep, body: TagRunRequest, session: DbDep, user: UserDep) -> dict:
    from tgbot.services.common import get_chat_settings

    settings = await get_chat_settings(session, chat.id)
    members = await tagging.audience_members(
        session, chat.id, body.audience, settings, user_ids=body.user_ids or None
    )
    if not members:
        raise HTTPException(status_code=422, detail="Нет участников в выбранной аудитории")
    job = await jobs.create_job(
        session,
        job_type="tag_broadcast",
        chat_id=chat.id,
        created_by_id=user.id,
        payload={
            "audience": body.audience,
            "text": body.text,
            "user_ids": body.user_ids
            or ([member.user_id for member, _ in members] if body.audience == "selected" else []),
        },
    )
    return {"job_id": job.id, "recipients": len(members)}


@router.get("/chats/{chat_id}/tag-runs")
async def list_tag_runs(chat: ChatDep, session: DbDep) -> list[dict]:
    rows = (
        await session.execute(
            select(Job)
            .where(Job.chat_id == chat.id, Job.type == "tag_broadcast")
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
            "payload": job.payload,
            "created_at": job.created_at.isoformat(),
            "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        }
        for job in rows
    ]


@router.get("/tag-runs/{job_id}")
async def get_tag_run(job_id: int, session: DbDep, user: UserDep) -> dict:
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if user.role != "owner" and job.created_by_id != user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")
    return {
        "id": job.id,
        "type": job.type,
        "status": job.status,
        "progress": job.progress,
        "total": job.total,
        "error": job.error,
        "payload": job.payload,
        "created_at": job.created_at.isoformat(),
    }


@router.post("/tag-runs/{job_id}/cancel", dependencies=[Depends(require_csrf)])
async def cancel_tag_run(job_id: int, session: DbDep, user: UserDep) -> dict:
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if user.role != "owner" and job.created_by_id != user.id:
        raise HTTPException(status_code=403, detail="Нет доступа")
    if job.status in {"queued", "retry"}:
        job.status = "cancelled"
        return {"ok": True}
    raise HTTPException(status_code=409, detail="Задача уже выполняется или завершена")


@router.post("/chats/{chat_id}/randomize", dependencies=[Depends(require_csrf)])
async def randomize(chat: ChatDep, body: RandomRequest, session: DbDep, user: UserDep) -> dict:
    from tgbot.services.common import get_chat_settings

    settings = await get_chat_settings(session, chat.id)
    result = await randomizer.draw_winners(
        session,
        chat,
        settings,
        audience=body.audience,
        count=body.count,
        actor_id=user.id,
        exclude_admins=body.exclude_admins,
    )
    if not result["ok"]:
        raise HTTPException(status_code=422, detail="Нет подходящих участников")
    return {
        "ok": True,
        "candidates": result["candidates"],
        "winners": [
            {"tg_id": winner.tg_id, "display_name": winner.display_name, "username": winner.username}
            for winner in result["winners"]
        ],
        "text": randomizer.format_winners_text(result["winners"]),
    }


@router.get("/chats/{chat_id}/random-draws")
async def random_history(chat: ChatDep, session: DbDep) -> list[dict]:
    rows = (
        await session.execute(
            select(RandomDraw)
            .where(RandomDraw.chat_id == chat.id)
            .order_by(RandomDraw.created_at.desc())
            .limit(30)
        )
    ).scalars()
    return [
        {
            "id": draw.id,
            "audience": draw.audience,
            "winners": draw.winners,
            "created_at": draw.created_at.isoformat(),
        }
        for draw in rows
    ]
