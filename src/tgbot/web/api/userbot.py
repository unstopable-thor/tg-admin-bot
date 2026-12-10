from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from tgbot.services.userbot import UserbotUnavailable
from tgbot.web.api.deps import CtxDep, DbDep, OwnerDep
from tgbot.web.auth import require_csrf

router = APIRouter(prefix="/userbot", tags=["userbot"])


class PhoneBody(BaseModel):
    phone: str


class CodeBody(BaseModel):
    code: str


class PasswordBody(BaseModel):
    password: str


@router.get("/status")
async def status(ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    return await ctx.userbot.status(session)


@router.post("/login/start", dependencies=[Depends(require_csrf)])
async def login_start(body: PhoneBody, ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    try:
        return await ctx.userbot.login_start(session, body.phone.strip())
    except UserbotUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось отправить код: {exc}") from exc


@router.post("/login/code", dependencies=[Depends(require_csrf)])
async def login_code(body: CodeBody, ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    try:
        return await ctx.userbot.login_code(session, body.code.strip())
    except UserbotUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось войти: {exc}") from exc


@router.post("/login/password", dependencies=[Depends(require_csrf)])
async def login_password(body: PasswordBody, ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    try:
        return await ctx.userbot.login_password(session, body.password)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось войти: {exc}") from exc


@router.post("/qr/start", dependencies=[Depends(require_csrf)])
async def qr_start(ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    try:
        return await ctx.userbot.qr_start(session)
    except UserbotUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось создать QR: {exc}") from exc


@router.get("/qr/status")
async def qr_status(ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    return await ctx.userbot.qr_status(session)


@router.post("/qr/cancel", dependencies=[Depends(require_csrf)])
async def qr_cancel(ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    await ctx.userbot.logout(session)
    return {"ok": True}


@router.post("/logout", dependencies=[Depends(require_csrf)])
async def logout(ctx: CtxDep, session: DbDep, user: OwnerDep) -> dict:
    await ctx.userbot.logout(session)
    return {"ok": True}
