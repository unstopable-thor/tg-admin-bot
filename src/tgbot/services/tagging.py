from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any, Literal

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatMember, ChatSettings, TagSelection, User
from tgbot.services.common import merged_config
from tgbot.utils.mentions import batch_mentions
from tgbot.utils.text import sanitize_telegram_html, truncate
from tgbot.utils.time import now_utc

Audience = Literal["all", "active", "inactive", "selected"]


async def _base_members(
    session: AsyncSession,
    chat_id: int,
    *,
    active_days: int,
    audience: Audience,
) -> list[tuple[ChatMember, User]]:
    stmt = (
        select(ChatMember, User)
        .join(User, User.id == ChatMember.user_id)
        .where(
            ChatMember.chat_id == chat_id,
            ChatMember.is_bot.is_(False),
            ChatMember.status.in_(["member", "restricted", "administrator", "creator"]),
        )
        .order_by(ChatMember.points.desc())
    )
    if audience == "active":
        cutoff = now_utc() - timedelta(days=active_days)
        stmt = stmt.where(ChatMember.last_activity_at.is_not(None), ChatMember.last_activity_at >= cutoff)
    elif audience == "inactive":
        cutoff = now_utc() - timedelta(days=active_days)
        stmt = stmt.where((ChatMember.last_activity_at.is_(None)) | (ChatMember.last_activity_at < cutoff))
    return list((await session.execute(stmt)).all())


async def audience_members(
    session: AsyncSession,
    chat_id: int,
    audience: Audience,
    settings: ChatSettings,
    *,
    user_ids: list[int] | None = None,
) -> list[tuple[ChatMember, User]]:
    cfg = merged_config(settings, "tagging")
    if audience == "selected" or user_ids:
        stmt = (
            select(ChatMember, User)
            .join(User, User.id == ChatMember.user_id)
            .join(
                TagSelection,
                (TagSelection.user_id == ChatMember.user_id) & (TagSelection.chat_id == ChatMember.chat_id),
            )
            .where(ChatMember.chat_id == chat_id, ChatMember.is_bot.is_(False))
            .order_by(ChatMember.points.desc())
        )
        if user_ids:
            stmt = stmt.where(ChatMember.user_id.in_(user_ids))
        return list((await session.execute(stmt)).all())
    return await _base_members(session, chat_id, active_days=cfg.active_days, audience=audience)


async def audience_count(
    session: AsyncSession,
    chat_id: int,
    audience: Audience,
    settings: ChatSettings,
    *,
    user_ids: list[int] | None = None,
) -> int:
    return len(await audience_members(session, chat_id, audience, settings, user_ids=user_ids))


async def list_selection(session: AsyncSession, chat_id: int) -> list[User]:
    rows = (
        await session.execute(
            select(User)
            .join(TagSelection, TagSelection.user_id == User.id)
            .where(TagSelection.chat_id == chat_id)
            .order_by(User.first_name.asc())
        )
    ).scalars()
    return list(rows)


async def set_selection(
    session: AsyncSession,
    chat_id: int,
    user_ids: list[int],
    *,
    selected_by_user_id: int | None = None,
) -> int:
    await session.execute(delete(TagSelection).where(TagSelection.chat_id == chat_id))
    for user_id in user_ids:
        session.add(TagSelection(chat_id=chat_id, user_id=user_id, selected_by_id=selected_by_user_id))
    await session.flush()
    return len(user_ids)


async def toggle_selection(
    session: AsyncSession, chat_id: int, user_id: int, *, selected_by_user_id: int | None = None
) -> bool:
    existing = await session.get(TagSelection, (chat_id, user_id))
    if existing:
        await session.delete(existing)
        return False
    session.add(TagSelection(chat_id=chat_id, user_id=user_id, selected_by_id=selected_by_user_id))
    return True


async def clear_selection(session: AsyncSession, chat_id: int) -> None:
    await session.execute(delete(TagSelection).where(TagSelection.chat_id == chat_id))


async def broadcast_mentions(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    members: list[tuple[ChatMember, User]],
    *,
    text: str = "",
    on_progress: Any | None = None,
) -> dict[str, Any]:
    cfg = merged_config(settings, "tagging")
    text = sanitize_telegram_html(text)
    batch_size = max(1, min(cfg.batch_size, 50))
    delay = max(0.3, cfg.delay_ms / 1000)
    max_messages = max(1, cfg.max_messages)
    users = [user for _, user in members]
    batches = batch_mentions(users, batch_size)[:max_messages]
    sent = 0
    failed = 0
    skipped = len(users) - min(len(users), len(batches) * batch_size)

    for index, batch in enumerate(batches):
        body = f"{truncate(text, 3500)}\n\n{batch}" if text else batch
        for _attempt in range(3):
            try:
                await bot.send_message(
                    chat.tg_id,
                    truncate(body, 4096),
                    parse_mode="HTML",
                    disable_web_page_preview=True,
                )
                sent += 1
                break
            except TelegramRetryAfter as exc:
                await asyncio.sleep(int(getattr(exc, "retry_after", 3)) + 1)
            except TelegramAPIError:
                failed += 1
                break
        if on_progress:
            await on_progress(index + 1, len(batches))
        if index < len(batches) - 1:
            await asyncio.sleep(delay)
    return {
        "sent": sent,
        "failed": failed,
        "skipped": skipped,
        "recipients": len(users),
        "messages": len(batches),
    }


async def tag_stats(session: AsyncSession, chat_id: int) -> dict[str, int]:
    total = (
        await session.execute(
            select(func.count(ChatMember.id)).where(
                ChatMember.chat_id == chat_id, ChatMember.is_bot.is_(False)
            )
        )
    ).scalar_one()
    selected = (
        await session.execute(select(func.count(TagSelection.user_id)).where(TagSelection.chat_id == chat_id))
    ).scalar_one()
    return {"total": int(total or 0), "selected": int(selected or 0)}
