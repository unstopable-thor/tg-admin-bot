from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from tgbot.db.models import AiDigest, Chat
from tgbot.schemas.digests import (
    DIGEST_TITLES,
    DigestSettings,
    default_digest_settings,
)
from tgbot.services.common import write_audit
from tgbot.services.digests.generator import generate_digest
from tgbot.services.digests.scheduler import is_due, next_daily_run, parse_time_local
from tgbot.utils.time import iso_utc
from tgbot.web.api.deps import ChatDep, ChatWriteDep, CtxDep, DbDep, UserDep
from tgbot.web.auth import check_chat_access, require_csrf

router = APIRouter(tags=["digests"])


class DigestPatch(BaseModel):
    enabled: bool | None = None
    time_local: str | None = None
    target_chat_id: int | None = None
    settings: DigestSettings | None = None


class DigestTestBody(BaseModel):
    dry_run: bool = True


async def _rows(session, chat: Chat) -> list[AiDigest]:
    rows = list(
        (
            await session.execute(
                select(AiDigest).where(AiDigest.chat_id == chat.id).order_by(AiDigest.id.asc())
            )
        ).scalars()
    )
    if len(rows) < 5:
        from tgbot.services.seed import seed_chat

        await seed_chat(session, chat.id)
        rows = list(
            (
                await session.execute(
                    select(AiDigest).where(AiDigest.chat_id == chat.id).order_by(AiDigest.id.asc())
                )
            ).scalars()
        )
    return rows


def _serialize(digest: AiDigest) -> dict[str, Any]:
    settings = DigestSettings.model_validate(
        digest.settings or default_digest_settings(digest.kind).model_dump()
    )
    return {
        "id": digest.id,
        "kind": digest.kind,
        "title": DIGEST_TITLES.get(digest.kind, digest.kind),
        "enabled": digest.enabled,
        "time_local": digest.time_local,
        "timezone": digest.timezone,
        "target_chat_id": digest.target_chat_id,
        "settings": settings.model_dump(mode="json"),
        "next_run_at": iso_utc(digest.next_run_at),
        "last_run_at": iso_utc(digest.last_run_at),
        "last_status": digest.last_status,
        "last_error": digest.last_error,
        "last_content": digest.last_content,
        "last_message_id": digest.last_message_id,
    }


async def _get_digest(session, chat: Chat, kind: str) -> AiDigest:
    await _rows(session, chat)
    digest = (
        await session.execute(select(AiDigest).where(AiDigest.chat_id == chat.id, AiDigest.kind == kind))
    ).scalar_one_or_none()
    if digest is None:
        raise HTTPException(status_code=404, detail="Дайджест не найден")
    return digest


@router.get("/chats/{chat_id}/digests")
async def list_digests(chat: ChatDep, session: DbDep) -> dict:
    return {"items": [_serialize(row) for row in await _rows(session, chat)]}


@router.patch("/chats/{chat_id}/digests/{kind}", dependencies=[Depends(require_csrf)])
async def patch_digest(
    chat: ChatWriteDep,
    kind: str,
    body: DigestPatch,
    session: DbDep,
    ctx: CtxDep,
    user: UserDep,
) -> dict:
    digest = await _get_digest(session, chat, kind)
    if body.time_local is not None:
        try:
            parse_time_local(body.time_local)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        digest.time_local = body.time_local.strip()
    if "target_chat_id" in body.model_fields_set:
        target_id = body.target_chat_id
        if target_id is not None:
            target = await session.get(Chat, target_id)
            if target is None:
                raise HTTPException(status_code=404, detail="Целевой чат не найден")
            await check_chat_access(session, user, target, write=True)
        digest.target_chat_id = target_id
    if body.settings is not None:
        digest.settings = body.settings.model_dump(mode="json")
    if body.enabled is not None:
        digest.enabled = body.enabled
        if body.enabled:
            due, scheduled = is_due(
                time_local=digest.time_local,
                tz_name=digest.timezone,
                last_run_local_date=digest.last_run_local_date,
                catch_up_minutes=ctx.settings.digest_catch_up_minutes,
            )
            digest.next_run_at = scheduled if due else next_daily_run(digest.time_local, digest.timezone)
        else:
            digest.next_run_at = None
    elif digest.enabled and "time_local" in body.model_fields_set:
        due, scheduled = is_due(
            time_local=digest.time_local,
            tz_name=digest.timezone,
            last_run_local_date=digest.last_run_local_date,
            catch_up_minutes=ctx.settings.digest_catch_up_minutes,
        )
        digest.next_run_at = scheduled if due else next_daily_run(digest.time_local, digest.timezone)
    await write_audit(
        session,
        action="digest.update",
        actor_type="web",
        actor_id=int(user.id),
        chat_id=chat.id,
        entity_type="ai_digest",
        entity_id=digest.id,
        payload={"kind": kind, "fields": sorted(body.model_fields_set)},
    )
    return _serialize(digest)


@router.post("/chats/{chat_id}/digests/{kind}/test", dependencies=[Depends(require_csrf)])
async def test_digest(
    chat: ChatWriteDep,
    kind: str,
    body: DigestTestBody,
    session: DbDep,
    ctx: CtxDep,
    user: UserDep,
) -> dict:
    digest = await _get_digest(session, chat, kind)
    if not body.dry_run and ctx.bot is None:
        raise HTTPException(status_code=503, detail="Бот не запущен")
    if not body.dry_run and digest.target_chat_id is not None:
        target = await session.get(Chat, digest.target_chat_id)
        if target is None:
            raise HTTPException(status_code=404, detail="Целевой чат не найден")
        await check_chat_access(session, user, target, write=True)
    result = await generate_digest(
        session,
        ctx.ai,
        ctx.settings,
        chat,
        digest,
        dry_run=body.dry_run,
        bot=None if body.dry_run else ctx.bot,
        mark_run=False,
    )
    await write_audit(
        session,
        action="digest.test",
        actor_type="web",
        actor_id=int(user.id),
        chat_id=chat.id,
        entity_type="ai_digest",
        entity_id=digest.id,
        payload={"kind": kind, "dry_run": body.dry_run, "ok": result.get("ok", False)},
    )
    return result
