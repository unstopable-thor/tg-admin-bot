from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from tgbot.db.models import AuditLog, Chat, ChatAdmin, WebSession, WebUser
from tgbot.services.backup import create_backup_bytes
from tgbot.services.common import get_app_setting, set_app_setting, web_user_public
from tgbot.utils.security import hash_password
from tgbot.web.api.deps import CtxDep, DbDep, OwnerDep, UserDep
from tgbot.web.auth import require_csrf, revoke_all_sessions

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
    login: str | None = Field(default=None, max_length=64)
    username: str | None = None
    display_name: str = Field(default="Администратор", max_length=128)
    role: str = "admin"
    is_active: bool = True
    password: str | None = Field(default=None, min_length=8, max_length=128)
    chat_ids: list[int] | None = None


def _normalize_login(value: str | None) -> str | None:
    login = (value or "").strip().lower()
    return login or None


async def _user_chat_ids(session: DbDep, user_id: int) -> list[int]:
    rows = (
        await session.execute(select(ChatAdmin.chat_id).where(ChatAdmin.web_user_id == user_id))
    ).scalars()
    return sorted(rows)


async def _sync_user_chats(session: DbDep, user_id: int, chat_ids: list[int]) -> None:
    wanted = sorted(set(chat_ids))
    if wanted:
        found = set((await session.execute(select(Chat.id).where(Chat.id.in_(wanted)))).scalars())
        if found != set(wanted):
            raise HTTPException(status_code=422, detail="Один из выбранных чатов не найден")
    existing = {
        row.chat_id
        for row in (
            await session.execute(select(ChatAdmin).where(ChatAdmin.web_user_id == user_id))
        ).scalars()
    }
    for chat_id in existing - set(wanted):
        row = (
            await session.execute(
                select(ChatAdmin).where(ChatAdmin.web_user_id == user_id, ChatAdmin.chat_id == chat_id)
            )
        ).scalar_one_or_none()
        if row is not None:
            await session.delete(row)
    for chat_id in set(wanted) - existing:
        session.add(ChatAdmin(chat_id=chat_id, web_user_id=user_id, role="admin"))


async def _serialize_user(session: DbDep, row: WebUser) -> dict:
    return {**web_user_public(row), "chat_ids": await _user_chat_ids(session, row.id)}


@router.get("/web-users")
async def list_web_users(session: DbDep, user: OwnerDep) -> list[dict]:
    rows = (await session.execute(select(WebUser).order_by(WebUser.id.asc()))).scalars()
    return [await _serialize_user(session, row) for row in rows]


@router.post("/web-users", dependencies=[Depends(require_csrf)])
async def create_web_user(body: WebUserBody, session: DbDep, user: OwnerDep) -> dict:
    if body.role not in {"admin", "viewer"}:
        raise HTTPException(status_code=422, detail="Можно создать только администратора или наблюдателя")
    login = _normalize_login(body.login)
    if body.tg_id is None and login is None:
        raise HTTPException(status_code=422, detail="Укажите логин или Telegram ID")
    if login is not None and not body.password:
        raise HTTPException(status_code=422, detail="Для логина нужен пароль")
    if body.password and login is None:
        raise HTTPException(status_code=422, detail="Для пароля нужен логин")
    if body.tg_id is not None:
        existing = (
            await session.execute(select(WebUser).where(WebUser.tg_id == body.tg_id))
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=409, detail="Пользователь с таким Telegram ID уже есть")
    if login is not None:
        existing = (await session.execute(select(WebUser).where(WebUser.login == login))).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=409, detail="Такой логин уже занят")
    row = WebUser(
        tg_id=body.tg_id,
        login=login,
        username=body.username,
        display_name=body.display_name,
        role=body.role,
        is_active=body.is_active,
        password_hash=hash_password(body.password) if body.password else None,
    )
    session.add(row)
    await session.flush()
    await _sync_user_chats(session, row.id, body.chat_ids or [])
    return await _serialize_user(session, row)


@router.patch("/web-users/{user_id}", dependencies=[Depends(require_csrf)])
async def patch_web_user(user_id: int, body: WebUserBody, session: DbDep, user: OwnerDep) -> dict:
    row = await session.get(WebUser, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    data = body.model_dump(exclude_unset=True)
    if row.id == user.id and data.get("is_active") is False:
        raise HTTPException(status_code=422, detail="Нельзя отключить себя")
    if row.role == "owner":
        if data.get("role") not in (None, "owner"):
            raise HTTPException(status_code=422, detail="Нельзя изменить роль владельца")
        if data.get("is_active") is False:
            raise HTTPException(status_code=422, detail="Нельзя отключить владельца")
    if "role" in data and data["role"] not in {"admin", "viewer"} and row.role != "owner":
        raise HTTPException(status_code=422, detail="Некорректная роль")
    login = _normalize_login(data["login"]) if "login" in data else row.login
    if "login" in data:
        if body.tg_id is None and login is None:
            raise HTTPException(status_code=422, detail="Укажите логин или Telegram ID")
        if login is not None:
            existing = (
                await session.execute(select(WebUser).where(WebUser.login == login, WebUser.id != row.id))
            ).scalar_one_or_none()
            if existing is not None:
                raise HTTPException(status_code=409, detail="Такой логин уже занят")
        row.login = login
    if "tg_id" in data:
        if body.tg_id is not None:
            existing = (
                await session.execute(
                    select(WebUser).where(WebUser.tg_id == body.tg_id, WebUser.id != row.id)
                )
            ).scalar_one_or_none()
            if existing is not None:
                raise HTTPException(status_code=409, detail="Пользователь с таким Telegram ID уже есть")
        row.tg_id = body.tg_id
    for key in ("username", "display_name", "role", "is_active"):
        if key in data:
            setattr(row, key, data[key])
    if "password" in data:
        if not body.password:
            raise HTTPException(status_code=422, detail="Пароль не может быть пустым")
        if login is None:
            raise HTTPException(status_code=422, detail="Для пароля нужен логин")
        row.password_hash = hash_password(body.password)
        await revoke_all_sessions(session, row.id)
    if data.get("is_active") is False:
        await revoke_all_sessions(session, row.id)
    if "chat_ids" in data:
        await _sync_user_chats(session, row.id, body.chat_ids or [])
    return await _serialize_user(session, row)


@router.delete("/web-users/{user_id}", dependencies=[Depends(require_csrf)])
async def delete_web_user(user_id: int, session: DbDep, user: OwnerDep) -> dict:
    row = await session.get(WebUser, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if row.id == user.id:
        raise HTTPException(status_code=422, detail="Нельзя удалить себя")
    if row.role == "owner":
        raise HTTPException(status_code=422, detail="Нельзя удалить владельца")
    await revoke_all_sessions(session, row.id)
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
