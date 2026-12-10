from __future__ import annotations

from typing import Any

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.models import AiDigest, Chat
from tgbot.services.ai import AIService
from tgbot.services.digests.generator import generate_digest
from tgbot.services.digests.scheduler import is_due, next_daily_run
from tgbot.utils.time import now_utc


async def process_due_digests(
    bot: Bot | None,
    session: AsyncSession,
    settings: Settings,
    ai: AIService,
) -> dict[str, int]:
    rows = list(
        (
            await session.execute(
                select(AiDigest)
                .where(AiDigest.enabled.is_(True))
                .order_by(AiDigest.next_run_at.asc().nullsfirst(), AiDigest.id.asc())
            )
        ).scalars()
    )
    processed = 0
    sent = 0
    failed = 0
    for digest in rows:
        chat = await session.get(Chat, digest.chat_id)
        if chat is None or not chat.is_active:
            digest.enabled = False
            continue
        if digest.next_run_at is None:
            digest.next_run_at = next_daily_run(digest.time_local, digest.timezone)
            continue
        if digest.next_run_at > now_utc():
            continue
        due, scheduled = is_due(
            time_local=digest.time_local,
            tz_name=digest.timezone,
            last_run_local_date=digest.last_run_local_date,
            catch_up_minutes=settings.digest_catch_up_minutes,
        )
        if not due:
            digest.next_run_at = scheduled
            continue
        processed += 1
        result = await generate_digest(
            session,
            ai,
            settings,
            chat,
            digest,
            bot=bot,
        )
        if result.get("ok"):
            sent += 1
        else:
            failed += 1
        digest.next_run_at = next_daily_run(digest.time_local, digest.timezone)
    await session.flush()
    return {"processed": processed, "sent": sent, "failed": failed}


async def preview_digest(
    session: AsyncSession,
    settings: Settings,
    ai: AIService,
    chat: Chat,
    digest: AiDigest,
) -> dict[str, Any]:
    return await generate_digest(session, ai, settings, chat, digest, dry_run=True)
