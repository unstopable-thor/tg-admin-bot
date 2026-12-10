from __future__ import annotations

from datetime import timedelta
from typing import Any

from aiogram import Bot
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.base import utcnow
from tgbot.db.models import Chat, ChatSettings, Job, RagDocument
from tgbot.services import tagging
from tgbot.services.ai import AIService, AIUnavailable
from tgbot.services.rag import RagService, RagUnavailable
from tgbot.services.tagging import Audience

SUPPORTED_TYPES = {"tag_broadcast", "digest", "rag_index", "invite_list", "backfill"}


async def create_job(
    session: AsyncSession,
    *,
    job_type: str,
    chat_id: int | None = None,
    created_by_id: int | None = None,
    payload: dict[str, Any] | None = None,
) -> Job:
    job = Job(
        type=job_type,
        chat_id=chat_id,
        created_by_id=created_by_id,
        payload=payload or {},
        status="queued",
        run_after=utcnow(),
    )
    session.add(job)
    await session.flush()
    return job


async def claim_jobs(session: AsyncSession, *, limit: int = 3) -> list[Job]:
    now = utcnow()
    stmt = (
        select(Job)
        .where(
            Job.status.in_(["queued", "retry"]),
            Job.run_after <= now,
            or_(Job.locked_until.is_(None), Job.locked_until < now),
        )
        .order_by(Job.created_at.asc())
        .limit(limit)
    )
    jobs = list((await session.execute(stmt)).scalars())
    for job in jobs:
        job.status = "running"
        job.locked_until = now + timedelta(minutes=15)
        job.attempts += 1
    await session.flush()
    return jobs


async def recover_stuck_jobs(session: AsyncSession) -> int:
    """Return jobs whose worker lease expired to the retry queue."""
    now = utcnow()
    rows = (
        await session.execute(
            select(Job).where(Job.status == "running", Job.locked_until.is_not(None), Job.locked_until < now)
        )
    ).scalars()
    count = 0
    for job in rows:
        job.status = "retry"
        job.locked_until = None
        job.run_after = now
        job.error = "Worker lease expired; retried"
        count += 1
    await session.flush()
    return count


async def finish_job(
    session: AsyncSession,
    job: Job,
    *,
    status: str,
    error: str | None = None,
) -> None:
    job.status = status
    job.error = error[:2000] if error else None
    job.finished_at = utcnow() if status in {"done", "failed"} else None
    job.locked_until = None
    if status == "retry":
        job.run_after = utcnow() + timedelta(minutes=2 * max(1, job.attempts))
    await session.flush()


async def process_jobs(
    bot: Bot | None,
    session: AsyncSession,
    settings: Settings,
    *,
    ai: AIService,
    rag: RagService,
    event_sink=None,
    userbot=None,
) -> int:
    jobs = await claim_jobs(session)
    processed = 0
    for job in jobs:
        try:
            if job.type == "tag_broadcast":
                await _run_tag_job(bot, session, settings, job, event_sink)
            elif job.type == "rag_index":
                await _run_rag_job(session, rag, job, event_sink)
            elif job.type == "digest":
                await _run_digest_job(bot, session, ai, job, event_sink)
            elif job.type in {"invite_list", "backfill"}:
                if userbot is None or not userbot.available:
                    raise RuntimeError("Userbot не подключён")
                if job.type == "invite_list":
                    await userbot.run_invite_job(session, job, event_sink)
                else:
                    await userbot.run_backfill_job(session, job, event_sink)
            else:
                raise RuntimeError(f"Неизвестный тип задачи: {job.type}")
            await finish_job(session, job, status="done")
        except Exception as exc:  # noqa: BLE001 - jobs must persist failures
            if job.attempts < 3:
                await finish_job(session, job, status="retry", error=str(exc))
            else:
                await finish_job(session, job, status="failed", error=str(exc))
            if event_sink:
                await event_sink("job.failed", {"job_id": job.id, "type": job.type, "error": str(exc)[:500]})
        processed += 1
    return processed


async def _progress(session: AsyncSession, job: Job, value: int, total: int, event_sink=None) -> None:
    job.progress = value
    job.total = total
    await session.flush()
    if event_sink:
        await event_sink(
            "job.progress",
            {"job_id": job.id, "type": job.type, "progress": value, "total": total},
        )


async def _run_tag_job(
    bot: Bot | None,
    session: AsyncSession,
    settings: Settings,
    job: Job,
    event_sink=None,
) -> None:
    if bot is None:
        raise RuntimeError("Бот не запущен")
    chat = await session.get(Chat, job.chat_id)
    if chat is None:
        raise RuntimeError("Чат не найден")
    chat_settings = await session.get(ChatSettings, chat.id)
    if chat_settings is None:
        raise RuntimeError("Настройки чата не найдены")
    payload = job.payload or {}
    audience: Audience = payload.get("audience", "all")
    text = str(payload.get("text", ""))
    user_ids = [int(value) for value in payload.get("user_ids", [])]
    members = await tagging.audience_members(
        session, chat.id, audience, chat_settings, user_ids=user_ids or None
    )
    await _progress(session, job, 0, len(members), event_sink)

    async def on_progress(done: int, total: int) -> None:
        await _progress(session, job, done, total, event_sink)

    result = await tagging.broadcast_mentions(
        bot, session, chat, chat_settings, members, text=text, on_progress=on_progress
    )
    job.error = None
    job.payload = {**(job.payload or {}), "result": result}
    if event_sink:
        await event_sink("tag.completed", {"job_id": job.id, "chat_id": chat.id, **result})


async def _run_rag_job(session: AsyncSession, rag: RagService, job: Job, event_sink=None) -> None:
    payload = job.payload or {}
    document = await session.get(RagDocument, int(payload.get("document_id", 0)))
    if document is None:
        raise RuntimeError("Документ не найден")
    if not rag.enabled:
        raise RagUnavailable("RAG выключен")
    document.status = "indexing"
    await session.flush()
    try:
        count = await rag.index_document(
            chat_id=document.chat_id,
            document_id=document.id,
            title=document.title,
            text=document.content,
            source_type=document.source_type,
        )
    except Exception as exc:
        document.status = "failed"
        raise exc
    document.chunks = count
    document.status = "ready" if count else "empty"
    await _progress(session, job, 1, 1, event_sink)


async def _run_digest_job(
    bot: Bot | None,
    session: AsyncSession,
    ai: AIService,
    job: Job,
    event_sink=None,
) -> None:
    if bot is None:
        raise RuntimeError("Бот не запущен")
    chat = await session.get(Chat, job.chat_id)
    settings = await session.get(ChatSettings, chat.id) if chat else None
    if chat is None or settings is None:
        raise RuntimeError("Чат не найден")
    try:
        result = await ai.summarize(session, chat, settings, limit=int((job.payload or {}).get("limit", 100)))
    except AIUnavailable as exc:
        if "Нет сообщений" in str(exc):
            await _progress(session, job, 1, 1, event_sink)
            return
        raise
    text = result.text.strip()
    if not text:
        await _progress(session, job, 1, 1, event_sink)
        return
    await bot.send_message(chat.tg_id, text[:4096], parse_mode=None)
    await _progress(session, job, 1, 1, event_sink)
