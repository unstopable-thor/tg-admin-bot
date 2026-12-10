from __future__ import annotations

import time
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.context import AppContext
from tgbot.db.base import utcnow
from tgbot.db.models import Chat, ChatAdmin, WebSession, WebUser
from tgbot.services.common import web_user_public
from tgbot.utils.security import (
    constant_compare,
    hash_token,
    new_token,
    verify_password,
    verify_telegram_login,
)

_login_attempts: dict[str, list[float]] = {}


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_settings(request: Request) -> Settings:
    return request.app.state.ctx.settings


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield the request-scoped session opened by the HTTP middleware.

    The middleware commits before the response is sent, avoiding a race where a
    client immediately calls the API after a mutation and does not see it yet.
    """
    session = getattr(request.state, "db", None)
    if session is not None:
        yield session
        return
    ctx: AppContext = request.app.state.ctx
    async with ctx.db.session() as fallback:
        yield fallback


DbDep = Annotated[AsyncSession, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
CtxDep = Annotated[AppContext, Depends(get_ctx)]


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit_login(request: Request, settings: Settings) -> None:
    ip = _client_ip(request)
    now = time.monotonic()
    window = _login_attempts.setdefault(ip, [])
    window[:] = [item for item in window if now - item < 60]
    if len(window) >= settings.login_rate_limit_per_minute:
        raise HTTPException(status_code=429, detail="Слишком много попыток входа. Подождите минуту.")
    window.append(now)


async def create_session(
    session: AsyncSession,
    settings: Settings,
    user: WebUser,
    *,
    request: Request,
    response: Response,
) -> WebSession:
    token = new_token(32)
    csrf = new_token(24)
    row = WebSession(
        token_hash=hash_token(token),
        web_user_id=user.id,
        csrf_token=csrf,
        ip=_client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:255],
        expires_at=utcnow() + timedelta(days=settings.session_ttl_days),
    )
    user.last_login_at = utcnow()
    session.add(row)
    await session.flush()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        max_age=settings.session_ttl_days * 86400,
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf,
        httponly=False,
        secure=settings.secure_cookies,
        samesite="lax",
        max_age=settings.session_ttl_days * 86400,
        path="/",
    )
    return row


async def current_session(request: Request, session: AsyncSession) -> tuple[WebUser, WebSession] | None:
    settings: Settings = request.app.state.ctx.settings
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    row = (
        await session.execute(select(WebSession).where(WebSession.token_hash == hash_token(token)))
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None or row.expires_at < utcnow():
        return None
    user = await session.get(WebUser, row.web_user_id)
    if user is None or not user.is_active:
        return None
    if (utcnow() - row.last_seen_at).total_seconds() > 300:
        row.last_seen_at = utcnow()
    return user, row


async def require_user(request: Request, session: DbDep) -> WebUser:
    result = await current_session(request, session)
    if result is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Требуется авторизация")
    user, row = result
    request.state.web_session = row
    request.state.csrf_token = row.csrf_token
    return user


UserDep = Annotated[WebUser, Depends(require_user)]


async def require_owner(user: UserDep) -> WebUser:
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Доступно только владельцу")
    return user


OwnerDep = Annotated[WebUser, Depends(require_owner)]


async def require_csrf(request: Request, user: UserDep) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    expected = getattr(request.state, "csrf_token", None)
    provided = request.headers.get("x-csrf-token", "")
    if not expected or not constant_compare(str(expected), str(provided)):
        raise HTTPException(status_code=403, detail="CSRF-токен неверен")


async def can_access_chat(session: AsyncSession, user: WebUser, chat: Chat, *, write: bool = True) -> bool:
    if user.role == "owner":
        return True
    if user.role == "viewer" and write:
        return False
    row = (
        await session.execute(
            select(ChatAdmin).where(ChatAdmin.chat_id == chat.id, ChatAdmin.web_user_id == user.id)
        )
    ).scalar_one_or_none()
    if row is None:
        return False
    return row.role in {"admin", "owner"} or not write


async def get_chat_or_404(session: AsyncSession, chat_id: int) -> Chat:
    chat = await session.get(Chat, chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="Чат не найден")
    return chat


async def check_chat_access(session: AsyncSession, user: WebUser, chat: Chat, *, write: bool = True) -> None:
    if not await can_access_chat(session, user, chat, write=write):
        raise HTTPException(status_code=403, detail="Нет доступа к этому чату")


def password_login_available(settings: Settings) -> bool:
    return bool(settings.admin_password_hash or settings.admin_password)


def check_password(settings: Settings, password: str) -> bool:
    if settings.admin_password_hash:
        return verify_password(password, settings.admin_password_hash)
    if settings.admin_password:
        return constant_compare(settings.admin_password, password)
    return False


async def ensure_owner_web_user(session: AsyncSession, settings: Settings) -> WebUser:
    owner = (
        await session.execute(select(WebUser).where(WebUser.role == "owner").limit(1))
    ).scalar_one_or_none()
    if owner is not None:
        return owner
    owner = WebUser(
        tg_id=settings.owners[0] if settings.owners else None,
        display_name="Владелец",
        role="owner",
        is_active=True,
    )
    session.add(owner)
    await session.flush()
    return owner


async def login_telegram_user(
    session: AsyncSession, settings: Settings, payload: dict[str, str]
) -> WebUser | None:
    if not verify_telegram_login(payload, settings.bot_token):
        return None
    try:
        tg_id = int(payload.get("id", "0"))
    except ValueError:
        return None
    user = (await session.execute(select(WebUser).where(WebUser.tg_id == tg_id))).scalar_one_or_none()
    if user is not None:
        return user if user.is_active else None
    if tg_id not in settings.owners:
        return None
    user = WebUser(
        tg_id=tg_id,
        username=payload.get("username"),
        display_name=(payload.get("first_name") or "Владелец")[:128],
        role="owner",
        is_active=True,
    )
    session.add(user)
    await session.flush()
    return user


async def revoke_all_sessions(session: AsyncSession, user_id: int) -> None:
    rows = (await session.execute(select(WebSession).where(WebSession.web_user_id == user_id))).scalars()
    for row in rows:
        row.revoked_at = utcnow()


def auth_payload(user: WebUser) -> dict:
    return {"user": web_user_public(user), "csrf_token": None}
