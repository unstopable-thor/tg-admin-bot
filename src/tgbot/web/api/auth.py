from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from tgbot.utils.security import verify_password
from tgbot.web.auth import (
    CtxDep,
    DbDep,
    check_password,
    create_session,
    current_session,
    login_telegram_user,
    password_login_available,
    rate_limit_login,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _flags(request: Request) -> dict:
    settings = request.app.state.ctx.settings
    return {
        "password_login": password_login_available(settings),
        "telegram_login": bool(settings.telegram_login_enabled and settings.bot_token),
        "bot_username": settings.bot_username,
    }


@router.get("/config")
async def auth_config(request: Request) -> dict:
    return {"flags": _flags(request)}


class LoginRequest(BaseModel):
    login: str | None = None
    password: str


class TelegramLoginRequest(BaseModel):
    payload: dict[str, str]


def _auth_response(request: Request, user, csrf: str) -> dict:
    ctx = request.app.state.ctx
    return {
        "user": {
            "id": user.id,
            "tg_id": user.tg_id,
            "login": user.login,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
        },
        "csrf_token": csrf,
        "flags": {
            "password_login": password_login_available(ctx.settings),
            "telegram_login": bool(ctx.settings.telegram_login_enabled and ctx.settings.bot_token),
            "bot_username": ctx.settings.bot_username,
        },
    }


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: DbDep,
    ctx: CtxDep,
) -> dict:
    rate_limit_login(request, ctx.settings)
    if body.login and body.login.strip():
        from sqlalchemy import select

        from tgbot.db.models import WebUser

        user = (
            await session.execute(select(WebUser).where(WebUser.login == body.login.strip().lower()))
        ).scalar_one_or_none()
        if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Неверный логин или пароль")
        row = await create_session(session, ctx.settings, user, request=request, response=response)
        return _auth_response(request, user, row.csrf_token)
    if not password_login_available(ctx.settings):
        raise HTTPException(status_code=400, detail="Вход по паролю не настроен")
    if not check_password(ctx.settings, body.password):
        raise HTTPException(status_code=401, detail="Неверный пароль")
    from sqlalchemy import select

    from tgbot.db.models import WebUser

    user = (
        await session.execute(select(WebUser).where(WebUser.role == "owner").limit(1))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="Владелец не найден")
    row = await create_session(session, ctx.settings, user, request=request, response=response)
    return _auth_response(request, user, row.csrf_token)


@router.post("/telegram")
async def login_with_telegram(
    body: TelegramLoginRequest,
    request: Request,
    response: Response,
    session: DbDep,
    ctx: CtxDep,
) -> dict:
    if not ctx.settings.bot_token:
        raise HTTPException(status_code=400, detail="Telegram-вход недоступен без BOT_TOKEN")
    rate_limit_login(request, ctx.settings)
    user = await login_telegram_user(session, ctx.settings, body.payload)
    if user is None:
        raise HTTPException(status_code=401, detail="Не удалось подтвердить Telegram-вход")
    row = await create_session(session, ctx.settings, user, request=request, response=response)
    return _auth_response(request, user, row.csrf_token)


@router.get("/me")
async def me(request: Request, session: DbDep) -> dict:
    result = await current_session(request, session)
    if result is None:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    user, row = result
    request.state.web_session = row
    request.state.csrf_token = row.csrf_token
    return _auth_response(request, user, row.csrf_token)


@router.post("/logout")
async def logout(request: Request, response: Response, session: DbDep) -> dict:
    result = await current_session(request, session)
    if result is not None:
        _, row = result
        from tgbot.db.base import utcnow

        row.revoked_at = utcnow()
    ctx = request.app.state.ctx
    response.delete_cookie(ctx.settings.session_cookie_name, path="/")
    response.delete_cookie(ctx.settings.csrf_cookie_name, path="/")
    return {"ok": True}
