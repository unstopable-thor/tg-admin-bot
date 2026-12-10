from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from tgbot.db.models import AuditLog, Chat, WebSession, WebUser
from tgbot.services.backup import create_backup_bytes
from tgbot.services.common import get_app_setting, set_app_setting, web_user_public
from tgbot.web.api.deps import CtxDep, DbDep, OwnerDep, UserDep
from tgbot.web.auth import require_csrf

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
async def health(session: DbDep, ctx: CtxDep) -> dict:
    db_ok = True
    try:
        await session.execute(select(func.count(Chat.id)))
    except Exception:
        db_ok = False
    userbot = await ctx.userbot.status(session)
    return {
        "ok": db_ok,
        "database": db_ok,
        "bot": {
            "enabled": ctx.settings.bot_enabled,
            "token_configured": bool(ctx.settings.bot_token),
            "polling": ctx.polling_task is not None,
            "polling_active": ctx.polling_active,
            "polling_conflict": ctx.polling_conflict,
            "username": ctx.settings.bot_username or None,
            "mode": ctx.settings.bot_mode,
        },
        "userbot": userbot,
        "ai": {"available": ctx.ai.available, "model": ctx.settings.ai_model},
        "rag": {"enabled": ctx.rag.enabled},
    }


@router.get("/audit")
async def audit(
    session: DbDep,
    user: UserDep,
    limit: int = Query(default=100, ge=1, le=500),
    chat_id: int | None = None,
    action: str | None = None,
) -> list[dict]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if chat_id is not None:
        stmt = stmt.where(AuditLog.chat_id == chat_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    rows = list((await session.execute(stmt)).scalars())
    return [
        {
            "id": row.id,
            "actor_type": row.actor_type,
            "actor_id": row.actor_id,
            "action": row.action,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "chat_id": row.chat_id,
            "payload": row.payload,
            "ip": row.ip,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


@router.get("/settings")
async def get_settings(session: DbDep, user: OwnerDep) -> dict[str, Any]:
    keys = ["global_blacklist", "maintenance_mode", "default_welcome_text", "public_leaderboard"]
    return {key: await get_app_setting(session, key) for key in keys}


class AppSettingsPatch(BaseModel):
    global_blacklist: list[int] | None = None
    maintenance_mode: bool | None = None
    default_welcome_text: str | None = None
    public_leaderboard: bool | None = None


@router.patch("/settings", dependencies=[Depends(require_csrf)])
async def patch_settings(body: AppSettingsPatch, session: DbDep, user: OwnerDep) -> dict:
    data = body.model_dump(exclude_unset=True)
    for key, value in data.items():
        await set_app_setting(session, key, value)
    return data


@router.get("/backup")
async def backup(ctx: CtxDep, user: OwnerDep) -> Response:
    data = create_backup_bytes(ctx.settings)
    filename = f"tg-admin-bot-backup-{datetime.utcnow():%Y%m%d-%H%M%S}.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class WebUserBody(BaseModel):
    tg_id: int | None = None
    username: str | None = None
    display_name: str = Field(default="Администратор", max_length=128)
    role: str = "admin"
    is_active: bool = True


@router.get("/web-users")
async def list_web_users(session: DbDep, user: OwnerDep) -> list[dict]:
    rows = (await session.execute(select(WebUser).order_by(WebUser.id.asc()))).scalars()
    return [web_user_public(row) for row in rows]


@router.post("/web-users", dependencies=[Depends(require_csrf)])
async def create_web_user(body: WebUserBody, session: DbDep, user: OwnerDep) -> dict:
    if body.role not in {"owner", "admin", "viewer"}:
        raise HTTPException(status_code=422, detail="Некорректная роль")
    if body.tg_id is not None:
        existing = (
            await session.execute(select(WebUser).where(WebUser.tg_id == body.tg_id))
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=409, detail="Пользователь с таким Telegram ID уже есть")
    row = WebUser(
        tg_id=body.tg_id,
        username=body.username,
        display_name=body.display_name,
        role=body.role,
        is_active=body.is_active,
    )
    session.add(row)
    await session.flush()
    return web_user_public(row)


@router.patch("/web-users/{user_id}", dependencies=[Depends(require_csrf)])
async def patch_web_user(user_id: int, body: WebUserBody, session: DbDep, user: OwnerDep) -> dict:
    row = await session.get(WebUser, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if row.id == user.id and body.is_active is False:
        raise HTTPException(status_code=422, detail="Нельзя отключить себя")
    data = body.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(row, key, value)
    return web_user_public(row)


@router.delete("/web-users/{user_id}", dependencies=[Depends(require_csrf)])
async def delete_web_user(user_id: int, session: DbDep, user: OwnerDep) -> dict:
    row = await session.get(WebUser, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if row.id == user.id:
        raise HTTPException(status_code=422, detail="Нельзя удалить себя")
    await session.delete(row)
    return {"ok": True}


@router.get("/sessions")
async def list_sessions(session: DbDep, user: UserDep) -> list[dict]:
    rows = (
        await session.execute(
            select(WebSession).where(WebSession.web_user_id == user.id).order_by(WebSession.created_at.desc())
        )
    ).scalars()
    return [
        {
            "id": row.id,
            "ip": row.ip,
            "user_agent": row.user_agent,
            "created_at": row.created_at.isoformat(),
            "expires_at": row.expires_at.isoformat(),
            "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
        }
        for row in rows
    ]


@router.post("/sessions/revoke-all", dependencies=[Depends(require_csrf)])
async def revoke_all(session: DbDep, user: UserDep) -> dict:
    from tgbot.web.auth import revoke_all_sessions

    await revoke_all_sessions(session, user.id)
    return {"ok": True}
