from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from tgbot.db.models import Chat, PostDelivery, PostTarget, ScheduledPost
from tgbot.services.common import write_audit
from tgbot.services.posts import (
    deliver_post,
    post_public,
    schedule_post,
    send_post_to_chat,
)
from tgbot.utils.text import sanitize_telegram_html
from tgbot.utils.time import as_naive_utc, now_utc
from tgbot.web.api.deps import CtxDep, DbDep, UserDep
from tgbot.web.auth import require_csrf

router = APIRouter(tags=["posts"])

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
    ".mp4",
    ".mov",
    ".pdf",
    ".doc",
    ".docx",
    ".zip",
}


class PostBody(BaseModel):
    title: str = Field(default="", max_length=255)
    content_html: str = Field(default="", max_length=4096)
    media: list[dict[str, Any]] = Field(default_factory=list, max_length=10)
    buttons: list[list[dict[str, Any]]] = Field(default_factory=list)
    disable_preview: bool = False
    silent: bool = False
    schedule_kind: Literal["once", "daily", "weekly", "monthly", "dates", "interval", "cron"] = "once"
    run_at: str | None = None
    run_dates: list[str] = Field(default_factory=list, max_length=100)
    interval_seconds: int | None = None
    cron_expr: str | None = None
    timezone: str = "Europe/Moscow"
    target_chat_ids: list[int] = Field(default_factory=list)
    catch_up_minutes: int = Field(default=60, ge=0, le=1440)


def _can_access_post(user, chats: list[Chat]) -> bool:
    return user.role == "owner" or bool(chats)


async def _post_chats(session, post: ScheduledPost) -> list[Chat]:
    ids = list(
        (await session.execute(select(PostTarget.chat_id).where(PostTarget.post_id == post.id))).scalars()
    )
    if not ids:
        return []
    return list((await session.execute(select(Chat).where(Chat.id.in_(ids)))).scalars())


async def _load_post(session, post_id: int) -> ScheduledPost:
    post = await session.get(ScheduledPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Пост не найден")
    return post


async def _check_post_access(session, user, post: ScheduledPost) -> list[Chat]:
    chats = await _post_chats(session, post)
    if user.role == "owner":
        return chats
    from tgbot.web.auth import can_access_chat

    for chat in chats:
        if await can_access_chat(session, user, chat, write=True):
            return chats
    raise HTTPException(status_code=403, detail="Нет доступа к этому посту")


def _parse_run_at(value: str | None, tz_name: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Некорректная дата запуска") from exc
    if parsed.tzinfo is None:
        try:
            zone = ZoneInfo(tz_name)
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Неизвестный часовой пояс") from exc
        parsed = parsed.replace(tzinfo=zone)
    return as_naive_utc(parsed)


def _validate_schedule(body: PostBody) -> None:
    from croniter import croniter

    try:
        ZoneInfo(body.timezone)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Неизвестный часовой пояс") from exc
    if body.schedule_kind in {"once", "daily", "weekly", "monthly"} and not body.run_at:
        raise HTTPException(status_code=422, detail="Укажите дату и время")
    if body.schedule_kind == "dates" and not body.run_dates:
        raise HTTPException(status_code=422, detail="Добавьте хотя бы одну дату")
    if body.schedule_kind == "interval" and (not body.interval_seconds or body.interval_seconds < 60):
        raise HTTPException(status_code=422, detail="Интервал должен быть не меньше 60 секунд")
    if body.schedule_kind == "cron":
        if not body.cron_expr or not croniter.is_valid(body.cron_expr):
            raise HTTPException(status_code=422, detail="Некорректное cron-выражение")


def _parse_run_dates(values: list[str], tz_name: str) -> list[str]:
    result: set[str] = set()
    for value in values:
        parsed = _parse_run_at(value, tz_name)
        if parsed is not None:
            result.add(parsed.isoformat())
    return sorted(result)


async def _apply(session, post: ScheduledPost, body: PostBody) -> None:
    post.title = body.title
    post.content_html = sanitize_telegram_html(body.content_html)
    post.media = body.media[:10]
    post.buttons = body.buttons
    post.disable_preview = body.disable_preview
    post.silent = body.silent
    post.schedule_kind = body.schedule_kind
    post.run_at = _parse_run_at(body.run_at, body.timezone)
    post.run_dates = _parse_run_dates(body.run_dates, body.timezone)
    post.interval_seconds = body.interval_seconds
    post.cron_expr = body.cron_expr
    post.timezone = body.timezone
    post.catch_up_minutes = body.catch_up_minutes
    schedule_post(post)


async def _set_targets(session, post: ScheduledPost, chats: list[Chat], body: PostBody) -> None:
    current = list((await session.execute(select(PostTarget).where(PostTarget.post_id == post.id))).scalars())
    for row in current:
        await session.delete(row)
    await session.flush()
    for chat_id in body.target_chat_ids:
        chat = await session.get(Chat, chat_id)
        if chat is None:
            continue
        session.add(PostTarget(post_id=post.id, chat_id=chat.id))


@router.get("/posts")
async def list_posts(session: DbDep, user: UserDep, chat_id: int | None = None) -> list[dict]:
    stmt = select(ScheduledPost).order_by(ScheduledPost.created_at.desc()).limit(200)
    if chat_id is not None:
        stmt = stmt.join(PostTarget, PostTarget.post_id == ScheduledPost.id).where(
            PostTarget.chat_id == chat_id
        )
    posts = list((await session.execute(stmt)).scalars())
    result = []
    for post in posts:
        chats = await _post_chats(session, post)
        if user.role != "owner" and not chats:
            continue
        if user.role != "owner":
            from tgbot.web.auth import can_access_chat

            allowed = False
            for chat in chats:
                if await can_access_chat(session, user, chat, write=False):
                    allowed = True
                    break
            if not allowed:
                continue
        result.append(post_public(post, [chat.id for chat in chats]))
    return result


@router.post("/posts/upload", dependencies=[Depends(require_csrf)])
async def upload_media(ctx: CtxDep, file: UploadFile = File(...)) -> dict:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=422, detail="Неподдерживаемый тип файла")
    data = await file.read()
    limit = ctx.settings.max_upload_mb * 1024 * 1024
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"Файл больше {ctx.settings.max_upload_mb} МБ")
    if not data:
        raise HTTPException(status_code=422, detail="Пустой файл")
    ctx.settings.media_dir.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    path = ctx.settings.media_dir / name
    path.write_bytes(data)
    media_type = {
        ".jpg": "photo",
        ".jpeg": "photo",
        ".png": "photo",
        ".webp": "photo",
        ".gif": "animation",
        ".mp4": "video",
        ".mov": "video",
        ".pdf": "document",
        ".doc": "document",
        ".docx": "document",
        ".zip": "document",
    }.get(ext, "document")
    return {
        "type": media_type,
        "path": str(path),
        "name": name,
        "original_name": file.filename,
        "size": len(data),
    }


@router.post("/posts", dependencies=[Depends(require_csrf)])
async def create_post(body: PostBody, session: DbDep, user: UserDep) -> dict:
    _validate_schedule(body)
    if not body.target_chat_ids:
        raise HTTPException(status_code=422, detail="Выберите хотя бы один чат")
    for chat_id in body.target_chat_ids:
        chat = await session.get(Chat, chat_id)
        if chat is None:
            raise HTTPException(status_code=404, detail=f"Чат {chat_id} не найден")
        from tgbot.web.auth import can_access_chat

        if not await can_access_chat(session, user, chat, write=True):
            raise HTTPException(status_code=403, detail=f"Нет доступа к чату {chat.title}")
    post = ScheduledPost(created_by_id=user.id)
    await _apply(session, post, body)
    session.add(post)
    await session.flush()
    await _set_targets(session, post, [], body)
    await write_audit(
        session,
        action="post.create",
        actor_type="web",
        actor_id=user.id,
        entity_type="post",
        entity_id=post.id,
        payload={"status": post.status},
    )
    return post_public(post, body.target_chat_ids)


@router.get("/posts/calendar")
async def calendar(session: DbDep, user: UserDep, chat_id: int | None = None) -> list[dict]:
    posts = await list_posts(session, user, chat_id)  # type: ignore[arg-type]
    return [
        {
            "id": post["id"],
            "title": post["title"],
            "next_run_at": post["next_run_at"],
            "status": post["status"],
            "targets": post["targets"],
        }
        for post in posts
        if post["next_run_at"]
    ]


@router.get("/posts/{post_id}")
async def get_post(post_id: int, session: DbDep, user: UserDep) -> dict:
    post = await _load_post(session, post_id)
    chats = await _check_post_access(session, user, post)
    data = post_public(post, [chat.id for chat in chats])
    data["deliveries"] = [
        {
            "id": row.id,
            "chat_id": row.chat_id,
            "status": row.status,
            "sent_at": row.sent_at.isoformat() if row.sent_at else None,
            "error": row.error,
        }
        for row in (
            await session.execute(
                select(PostDelivery)
                .where(PostDelivery.post_id == post.id)
                .order_by(PostDelivery.created_at.desc())
                .limit(50)
            )
        ).scalars()
    ]
    return data


@router.patch("/posts/{post_id}", dependencies=[Depends(require_csrf)])
async def update_post(post_id: int, body: PostBody, session: DbDep, user: UserDep) -> dict:
    post = await _load_post(session, post_id)
    await _check_post_access(session, user, post)
    _validate_schedule(body)
    await _apply(session, post, body)
    await _set_targets(session, post, [], body)
    return post_public(post, body.target_chat_ids)


@router.post("/posts/{post_id}/test", dependencies=[Depends(require_csrf)])
async def test_post(post_id: int, session: DbDep, ctx: CtxDep, user: UserDep, chat_id: int) -> dict:
    if ctx.bot is None:
        raise HTTPException(status_code=503, detail="Бот не запущен")
    post = await _load_post(session, post_id)
    await _check_post_access(session, user, post)
    chat = await session.get(Chat, chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="Чат не найден")
    try:
        ids = await send_post_to_chat(ctx.bot, chat, post)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось отправить: {exc}") from exc
    return {"ok": True, "message_ids": ids}


@router.post("/posts/{post_id}/pause", dependencies=[Depends(require_csrf)])
async def pause_post(post_id: int, session: DbDep, user: UserDep) -> dict:
    post = await _load_post(session, post_id)
    await _check_post_access(session, user, post)
    post.status = "paused"
    post.is_active = False
    return {"ok": True, "status": post.status}


@router.post("/posts/{post_id}/resume", dependencies=[Depends(require_csrf)])
async def resume_post(post_id: int, session: DbDep, user: UserDep) -> dict:
    post = await _load_post(session, post_id)
    await _check_post_access(session, user, post)
    post.is_active = True
    schedule_post(post, base=now_utc())
    return {
        "ok": True,
        "status": post.status,
        "next_run_at": post.next_run_at.isoformat() if post.next_run_at else None,
    }


@router.delete("/posts/{post_id}", dependencies=[Depends(require_csrf)])
async def delete_post(post_id: int, session: DbDep, user: UserDep) -> dict:
    post = await _load_post(session, post_id)
    await _check_post_access(session, user, post)
    await session.delete(post)
    return {"ok": True}


@router.post("/posts/{post_id}/deliver", dependencies=[Depends(require_csrf)])
async def deliver_now(post_id: int, session: DbDep, ctx: CtxDep, user: UserDep) -> dict:
    if ctx.bot is None:
        raise HTTPException(status_code=503, detail="Бот не запущен")
    post = await _load_post(session, post_id)
    await _check_post_access(session, user, post)
    result = await deliver_post(ctx.bot, session, post)
    return result
