from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.types import (
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
)
from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.models import Chat, PostDelivery, PostTarget, ScheduledPost
from tgbot.services.common import write_audit
from tgbot.utils.text import sanitize_telegram_html, truncate
from tgbot.utils.time import as_naive_utc, next_cron_run, now_utc, to_tz

CAPTION_LIMIT = 1024


def build_buttons(rows: list[list[dict[str, Any]]] | None) -> InlineKeyboardMarkup | None:
    if not rows:
        return None
    keyboard: list[list[InlineKeyboardButton]] = []
    for row in rows:
        buttons: list[InlineKeyboardButton] = []
        for item in row or []:
            label = str(item.get("label") or item.get("text") or "").strip()
            url = str(item.get("url") or "").strip()
            if label and url.startswith(("http://", "https://", "tg://")):
                buttons.append(InlineKeyboardButton(text=label[:64], url=url))
        if buttons:
            keyboard.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=keyboard) if keyboard else None


def _next_calendar_run(post: ScheduledPost, base: datetime) -> datetime | None:
    if post.run_at is None:
        return None
    anchor = to_tz(post.run_at, post.timezone)
    local_now = to_tz(base, post.timezone)
    candidate = anchor
    if post.schedule_kind == "daily":
        if candidate <= local_now:
            candidate += timedelta(days=(local_now.date() - candidate.date()).days)
            if candidate <= local_now:
                candidate += timedelta(days=1)
        return as_naive_utc(candidate)
    if post.schedule_kind == "weekly":
        if candidate <= local_now:
            candidate += timedelta(weeks=max(0, (local_now.date() - candidate.date()).days // 7))
            while candidate <= local_now:
                candidate += timedelta(weeks=1)
        return as_naive_utc(candidate)
    if post.schedule_kind == "monthly":
        months = max(
            0,
            (local_now.year - anchor.year) * 12 + (local_now.month - anchor.month),
        )
        candidate = anchor + relativedelta(months=months)
        while candidate <= local_now:
            months += 1
            candidate = anchor + relativedelta(months=months)
        return as_naive_utc(candidate)
    return None


def compute_next_run(post: ScheduledPost, *, base: datetime | None = None) -> datetime | None:
    base = base or now_utc()
    if post.schedule_kind == "once":
        return post.run_at
    if post.schedule_kind in {"daily", "weekly", "monthly"}:
        return _next_calendar_run(post, base)
    if post.schedule_kind == "dates":
        candidates: list[datetime] = []
        for value in post.run_dates or []:
            try:
                parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                continue
            parsed = as_naive_utc(parsed)
            if parsed > base:
                candidates.append(parsed)
        return min(candidates) if candidates else None
    if post.schedule_kind == "interval":
        interval = max(60, int(post.interval_seconds or 0))
        anchor = post.next_run_at or post.run_at or base
        nxt = anchor + timedelta(seconds=interval)
        while nxt <= base:
            nxt += timedelta(seconds=interval)
        return nxt
    if post.schedule_kind == "cron" and post.cron_expr:
        return next_cron_run(post.cron_expr, post.timezone, base)
    return None


def schedule_post(post: ScheduledPost, *, base: datetime | None = None) -> None:
    base = base or now_utc()
    if post.schedule_kind == "once":
        post.next_run_at = post.run_at
    elif post.schedule_kind == "interval":
        post.next_run_at = post.run_at or base + timedelta(seconds=int(post.interval_seconds or 0))
        if post.next_run_at <= base:
            post.next_run_at = compute_next_run(post, base=base)
    elif post.schedule_kind in {"daily", "weekly", "monthly", "dates", "cron"}:
        post.next_run_at = compute_next_run(post, base=base)
    post.status = "scheduled" if post.next_run_at else "draft"


def _media_input(media: dict[str, Any], caption: str | None):
    media_type = media.get("type", "photo")
    path = media.get("path")
    file_id = media.get("file_id")
    source = FSInputFile(path) if path and Path(path).exists() else (file_id or "")
    if media_type == "video":
        return InputMediaVideo(media=source, caption=caption, parse_mode="HTML")
    if media_type == "animation":
        return InputMediaAnimation(media=source, caption=caption, parse_mode="HTML")
    if media_type == "document":
        return InputMediaDocument(media=source, caption=caption, parse_mode="HTML")
    return InputMediaPhoto(media=source, caption=caption, parse_mode="HTML")


async def _send_with_retry(coro_factory, attempts: int = 3):
    last: Exception | None = None
    for _attempt in range(attempts):
        try:
            return await coro_factory()
        except TelegramRetryAfter as exc:
            await __import__("asyncio").sleep(int(exc.retry_after) + 1)
            last = exc
        except TelegramAPIError as exc:
            last = exc
            if "message is too long" in str(exc).lower():
                break
    if last:
        raise last
    return None


async def send_post_to_chat(bot: Bot, chat: Chat, post: ScheduledPost) -> list[int]:
    text = sanitize_telegram_html(post.content_html or "")
    keyboard = build_buttons(post.buttons)
    media = post.media or []
    sent_ids: list[int] = []

    if not media:
        message = await _send_with_retry(
            lambda: bot.send_message(
                chat.tg_id,
                truncate(text, 4096) or "…",
                parse_mode="HTML",
                reply_markup=keyboard,
                disable_web_page_preview=post.disable_preview,
                disable_notification=post.silent,
            )
        )
        return [message.message_id] if message else []

    if len(media) == 1:
        item = media[0]
        caption = truncate(text, CAPTION_LIMIT) if text else None
        file_id = item.get("file_id")
        path = item.get("path")
        source = FSInputFile(path) if path and Path(path).exists() else file_id
        if not source:
            raise RuntimeError("Файл поста не найден")
        method_name = {
            "photo": "send_photo",
            "video": "send_video",
            "animation": "send_animation",
            "document": "send_document",
        }.get(item.get("type", "photo"), "send_document")
        method = getattr(bot, method_name)
        message = await _send_with_retry(
            lambda: method(
                chat.tg_id,
                source,
                caption=caption,
                parse_mode="HTML",
                reply_markup=keyboard,
                disable_notification=post.silent,
            )
        )
        return [message.message_id] if message else []

    group = []
    for index, item in enumerate(media[:10]):
        caption = truncate(text, CAPTION_LIMIT) if index == 0 and text else None
        group.append(_media_input(item, caption))
    messages = await _send_with_retry(
        lambda: bot.send_media_group(
            chat.tg_id,
            group,
            disable_notification=post.silent,
        )
    )
    sent_ids = [message.message_id for message in messages or []]
    if keyboard:
        extra = await _send_with_retry(
            lambda: bot.send_message(
                chat.tg_id,
                "🔗 Ссылки:",
                reply_markup=keyboard,
                disable_notification=post.silent,
            )
        )
        if extra:
            sent_ids.append(extra.message_id)
    return sent_ids


async def deliver_post(
    bot: Bot,
    session: AsyncSession,
    post: ScheduledPost,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    scheduled_for = post.next_run_at or now_utc()
    targets = (await session.execute(select(PostTarget).where(PostTarget.post_id == post.id))).scalars()
    chats = []
    for target in targets:
        chat = await session.get(Chat, target.chat_id)
        if chat and chat.is_active:
            chats.append(chat)
    if not chats:
        post.last_error = "Нет активных целевых чатов"
        post.status = "failed"
        return {"ok": False, "sent": 0, "failed": 0, "error": post.last_error}

    sent = 0
    failed = 0
    errors: list[str] = []
    for chat in chats:
        delivery = PostDelivery(
            post_id=post.id,
            chat_id=chat.id,
            scheduled_for=scheduled_for,
            status="pending",
        )
        session.add(delivery)
        await session.flush()
        try:
            message_ids = await send_post_to_chat(bot, chat, post)
            delivery.status = "sent"
            delivery.sent_at = now_utc()
            delivery.telegram_message_id = message_ids[0] if message_ids else None
            sent += 1
        except Exception as exc:  # noqa: BLE001 - surface provider errors to UI
            delivery.status = "failed"
            delivery.error = str(exc)[:1000]
            failed += 1
            errors.append(f"{chat.title}: {exc}")
    post.last_error = "; ".join(errors)[:2000] if errors else None

    if post.schedule_kind == "once":
        post.status = "sent" if sent else "failed"
        post.next_run_at = None
    else:
        nxt = compute_next_run(post, base=now_utc())
        post.next_run_at = nxt
        if nxt:
            post.status = "scheduled"
        elif post.schedule_kind == "dates":
            post.status = "sent" if sent else "failed"
        else:
            post.status = "failed"
    await session.flush()
    return {"ok": sent > 0, "sent": sent, "failed": failed, "error": post.last_error}


async def claim_due_posts(
    session: AsyncSession, *, now: datetime | None = None, limit: int = 20
) -> list[ScheduledPost]:
    now = now or now_utc()
    stmt = (
        select(ScheduledPost)
        .where(
            ScheduledPost.status == "scheduled",
            ScheduledPost.is_active.is_(True),
            ScheduledPost.next_run_at.is_not(None),
            ScheduledPost.next_run_at <= now,
        )
        .order_by(ScheduledPost.next_run_at.asc())
        .limit(limit)
    )
    posts = list((await session.execute(stmt)).scalars())
    for post in posts:
        post.status = "sending"
    await session.flush()
    return posts


async def process_due_posts(bot: Bot, session: AsyncSession, *, settings: Settings) -> dict[str, int]:
    posts = await claim_due_posts(session)
    processed = 0
    failed = 0
    for post in posts:
        if post.next_run_at and (now_utc() - post.next_run_at) > timedelta(minutes=post.catch_up_minutes):
            post.status = "missed" if post.schedule_kind == "once" else "scheduled"
            if post.schedule_kind != "once":
                post.next_run_at = compute_next_run(post, base=now_utc())
                if not post.next_run_at and post.schedule_kind == "dates":
                    post.status = "missed"
                else:
                    post.status = "scheduled" if post.next_run_at else "failed"
            await session.flush()
            continue
        result = await deliver_post(bot, session, post, settings=settings)
        processed += 1
        if not result["ok"]:
            failed += 1
    return {"processed": processed, "failed": failed}


async def recover_stuck_posts(session: AsyncSession, *, older_than_minutes: int = 10) -> int:
    cutoff = now_utc() - timedelta(minutes=older_than_minutes)
    rows = (
        await session.execute(
            select(ScheduledPost).where(ScheduledPost.status == "sending", ScheduledPost.updated_at < cutoff)
        )
    ).scalars()
    count = 0
    for post in rows:
        post.status = "scheduled"
        if post.next_run_at is None:
            post.next_run_at = now_utc()
        count += 1
    return count


async def create_delivery_audit(
    session: AsyncSession, post: ScheduledPost, *, actor_id: int | None = None
) -> None:
    await write_audit(
        session,
        action="post.schedule",
        actor_type="web",
        actor_id=actor_id,
        chat_id=None,
        entity_type="post",
        entity_id=post.id,
        payload={
            "status": post.status,
            "next_run_at": post.next_run_at.isoformat() if post.next_run_at else None,
        },
    )


def post_public(post: ScheduledPost, targets: list[int] | None = None) -> dict[str, Any]:
    return {
        "id": post.id,
        "title": post.title,
        "content_html": post.content_html,
        "media": post.media or [],
        "buttons": post.buttons or [],
        "disable_preview": post.disable_preview,
        "silent": post.silent,
        "schedule_kind": post.schedule_kind,
        "run_at": post.run_at.isoformat() if post.run_at else None,
        "run_dates": post.run_dates or [],
        "interval_seconds": post.interval_seconds,
        "cron_expr": post.cron_expr,
        "timezone": post.timezone,
        "next_run_at": post.next_run_at.isoformat() if post.next_run_at else None,
        "status": post.status,
        "catch_up_minutes": post.catch_up_minutes,
        "last_error": post.last_error,
        "is_active": post.is_active,
        "targets": targets or [],
        "created_at": post.created_at.isoformat(),
        "updated_at": post.updated_at.isoformat(),
    }
