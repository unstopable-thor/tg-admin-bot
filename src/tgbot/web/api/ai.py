from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from tgbot.db.models import AiPersona, AiRequest, AiUsageDaily, RagDocument
from tgbot.services import ai_chat, jobs
from tgbot.services.ai import AIUnavailable, BudgetExceeded
from tgbot.services.common import get_chat_settings, merged_config
from tgbot.services.rag import RagUnavailable, extract_text
from tgbot.utils.time import iso_utc
from tgbot.web.api.deps import ChatDep, CtxDep, DbDep, UserDep
from tgbot.web.auth import require_csrf

router = APIRouter(tags=["ai"])


class AISettingsBody(BaseModel):
    enabled: bool | None = None
    persona_id: int | None = None
    triggers: dict[str, Any] | None = None
    cooldown_seconds: int | None = Field(default=None, ge=0, le=3600)
    context_messages: int | None = Field(default=None, ge=0, le=100)
    max_tokens: int | None = Field(default=None, ge=50, le=4000)
    temperature: float | None = Field(default=None, ge=0, le=2)
    rag_enabled: bool | None = None
    vision_enabled: bool | None = None
    moderation_enabled: bool | None = None
    moderation_threshold: float | None = Field(default=None, ge=0, le=1)
    daily_token_cap: int | None = Field(default=None, ge=0)
    auto_reply: bool | None = None
    model: str | None = None
    system_extra: str | None = None
    proactive_enabled: bool | None = None
    proactive_frequency: str | None = Field(default=None, pattern="^(1h|10h|30h|1min)$")
    proactive_only_when_active: bool | None = None
    proactive_active_window_minutes: int | None = Field(default=None, ge=5, le=240)
    rudeness: int | None = Field(default=None, ge=0, le=5)


class PersonaBody(BaseModel):
    name: str
    system_prompt: str
    style: str = "friendly"
    language: str = "auto"
    temperature: float = 0.7
    max_tokens: int = 600
    triggers: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False
    is_active: bool = True


class TestBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


class GeneratePostBody(BaseModel):
    brief: str = Field(min_length=1, max_length=4000)
    tone: str = "дружелюбный"
    length: str = "средний"


async def _serialize_persona(persona: AiPersona) -> dict:
    return {
        "id": persona.id,
        "name": persona.name,
        "system_prompt": persona.system_prompt,
        "style": persona.style,
        "language": persona.language,
        "temperature": persona.temperature,
        "max_tokens": persona.max_tokens,
        "triggers": persona.triggers or {},
        "is_default": persona.is_default,
        "is_active": persona.is_active,
    }


@router.get("/chats/{chat_id}/ai")
async def get_ai(chat: ChatDep, session: DbDep, ctx: CtxDep) -> dict:
    settings = await get_chat_settings(session, chat.id)
    cfg = merged_config(settings, "ai")
    personas = list(
        (
            await session.execute(
                select(AiPersona)
                .where((AiPersona.chat_id == chat.id) | (AiPersona.chat_id.is_(None)))
                .order_by(AiPersona.is_default.desc(), AiPersona.id.asc())
            )
        ).scalars()
    )
    docs = list(
        (
            await session.execute(
                select(RagDocument).where(RagDocument.chat_id == chat.id).order_by(RagDocument.id.desc())
            )
        ).scalars()
    )
    usage = await ctx.ai.usage_today(session, chat.id)
    state = await ai_chat.get_state(session, chat.id)
    return {
        "config": cfg.model_dump(mode="json"),
        "proactive": {
            "next_at": iso_utc(state.next_proactive_at),
            "last_at": iso_utc(state.last_proactive_at),
            "last_error": state.last_error,
        },
        "available": ctx.ai.available,
        "rag_available": ctx.rag.enabled,
        "vision_available": bool(ctx.settings.ai_vision_model),
        "usage_today": usage,
        "personas": [await _serialize_persona(persona) for persona in personas],
        "documents": [
            {
                "id": doc.id,
                "title": doc.title,
                "source_type": doc.source_type,
                "filename": doc.filename,
                "status": doc.status,
                "chunks": doc.chunks,
                "created_at": doc.created_at.isoformat(),
            }
            for doc in docs
        ],
    }


@router.patch("/chats/{chat_id}/ai", dependencies=[Depends(require_csrf)])
async def patch_ai(chat: ChatDep, body: AISettingsBody, session: DbDep, user: UserDep) -> dict:
    from tgbot.schemas.settings import ChatSettingsPatch
    from tgbot.services.common import update_settings

    patch = ChatSettingsPatch(ai=body.model_dump(exclude_unset=True))
    settings = await update_settings(session, chat, patch, actor_id=str(user.id))
    await ai_chat.reset_schedule(session, chat, settings)
    return merged_config(settings, "ai").model_dump(mode="json")


@router.get("/chats/{chat_id}/personas")
async def list_personas(chat: ChatDep, session: DbDep) -> list[dict]:
    rows = (
        await session.execute(
            select(AiPersona)
            .where((AiPersona.chat_id == chat.id) | (AiPersona.chat_id.is_(None)))
            .order_by(AiPersona.id.asc())
        )
    ).scalars()
    return [await _serialize_persona(persona) for persona in rows]


@router.post("/chats/{chat_id}/personas", dependencies=[Depends(require_csrf)])
async def create_persona(chat: ChatDep, body: PersonaBody, session: DbDep) -> dict:
    persona = AiPersona(chat_id=chat.id, **body.model_dump())
    session.add(persona)
    await session.flush()
    return await _serialize_persona(persona)


@router.patch("/personas/{persona_id}", dependencies=[Depends(require_csrf)])
async def patch_persona(persona_id: int, body: dict[str, Any], session: DbDep, user: UserDep) -> dict:
    persona = await session.get(AiPersona, persona_id)
    if persona is None:
        raise HTTPException(status_code=404, detail="Персона не найдена")
    for key in (
        "name",
        "system_prompt",
        "style",
        "language",
        "temperature",
        "max_tokens",
        "triggers",
        "is_default",
        "is_active",
    ):
        if key in body:
            setattr(persona, key, body[key])
    return await _serialize_persona(persona)


@router.delete("/personas/{persona_id}", dependencies=[Depends(require_csrf)])
async def delete_persona(persona_id: int, session: DbDep, user: UserDep) -> dict:
    persona = await session.get(AiPersona, persona_id)
    if persona is None:
        raise HTTPException(status_code=404, detail="Персона не найдена")
    await session.delete(persona)
    return {"ok": True}


@router.post("/chats/{chat_id}/ai/test", dependencies=[Depends(require_csrf)])
async def test_ai(chat: ChatDep, body: TestBody, session: DbDep, ctx: CtxDep, user: UserDep) -> dict:
    settings = await get_chat_settings(session, chat.id)
    try:
        result = await ctx.ai.generate_reply(session, chat, settings, None, body.prompt)
    except BudgetExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "text": result.text,
        "model": result.model,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
    }


@router.get("/chats/{chat_id}/ai/usage")
async def ai_usage(chat: ChatDep, session: DbDep) -> dict:
    rows = (
        await session.execute(
            select(AiUsageDaily)
            .where(AiUsageDaily.chat_id == chat.id)
            .order_by(AiUsageDaily.day.desc())
            .limit(30)
        )
    ).scalars()
    requests = (
        await session.execute(select(func.count(AiRequest.id)).where(AiRequest.chat_id == chat.id))
    ).scalar_one()
    return {
        "total_requests": int(requests or 0),
        "daily": [
            {
                "day": row.day.isoformat(),
                "requests": row.requests,
                "tokens_in": row.tokens_in,
                "tokens_out": row.tokens_out,
                "cost": row.cost,
            }
            for row in rows
        ],
    }


@router.post("/chats/{chat_id}/ai/generate-post", dependencies=[Depends(require_csrf)])
async def generate_post(chat: ChatDep, body: GeneratePostBody, ctx: CtxDep) -> dict:
    try:
        variants = await ctx.ai.generate_post_variants(brief=body.brief, tone=body.tone, length=body.length)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"variants": variants}


@router.post("/chats/{chat_id}/ai/documents", dependencies=[Depends(require_csrf)])
async def upload_document(
    chat: ChatDep, ctx: CtxDep, session: DbDep, user: UserDep, file: UploadFile = File(...)
) -> dict:
    if not ctx.rag.enabled:
        raise HTTPException(
            status_code=503, detail="RAG выключен. Установите extras '.[rag]' и включите RAG_ENABLED."
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="Пустой файл")
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Документ больше 15 МБ")
    try:
        text = extract_text(file.filename or "document.txt", data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Не удалось прочитать документ: {exc}") from exc
    if not text.strip():
        raise HTTPException(status_code=422, detail="В документе нет текста")
    doc = RagDocument(
        chat_id=chat.id,
        title=(file.filename or "Документ")[:255],
        source_type="file",
        filename=(file.filename or "")[:255],
        content=text[:2_000_000],
        status="pending",
    )
    session.add(doc)
    await session.flush()
    job = await jobs.create_job(
        session,
        job_type="rag_index",
        chat_id=chat.id,
        created_by_id=user.id,
        payload={"document_id": doc.id},
    )
    return {"document_id": doc.id, "job_id": job.id, "chars": len(text)}


@router.post("/chats/{chat_id}/ai/documents/{document_id}/reindex", dependencies=[Depends(require_csrf)])
async def reindex_document(chat: ChatDep, document_id: int, session: DbDep, user: UserDep) -> dict:
    doc = await session.get(RagDocument, document_id)
    if doc is None or doc.chat_id != chat.id:
        raise HTTPException(status_code=404, detail="Документ не найден")
    job = await jobs.create_job(
        session,
        job_type="rag_index",
        chat_id=chat.id,
        created_by_id=user.id,
        payload={"document_id": doc.id},
    )
    return {"job_id": job.id}


@router.delete("/chats/{chat_id}/ai/documents/{document_id}", dependencies=[Depends(require_csrf)])
async def delete_document(chat: ChatDep, document_id: int, session: DbDep, ctx: CtxDep) -> dict:
    doc = await session.get(RagDocument, document_id)
    if doc is None or doc.chat_id != chat.id:
        raise HTTPException(status_code=404, detail="Документ не найден")
    try:
        await ctx.rag.delete_document(chat.id, doc.id)
    except (RagUnavailable, Exception):
        pass
    await session.delete(doc)
    return {"ok": True}


@router.post("/chats/{chat_id}/ai/digest", dependencies=[Depends(require_csrf)])
async def create_digest(chat: ChatDep, session: DbDep, user: UserDep) -> dict:
    job = await jobs.create_job(
        session,
        job_type="digest",
        chat_id=chat.id,
        created_by_id=user.id,
        payload={"limit": 100},
    )
    return {"job_id": job.id}


@router.get("/chats/{chat_id}/ai/documents")
async def list_documents(chat: ChatDep, session: DbDep) -> list[dict]:
    rows = (
        await session.execute(
            select(RagDocument).where(RagDocument.chat_id == chat.id).order_by(RagDocument.id.desc())
        )
    ).scalars()
    return [
        {
            "id": doc.id,
            "title": doc.title,
            "source_type": doc.source_type,
            "filename": doc.filename,
            "status": doc.status,
            "chunks": doc.chunks,
            "created_at": doc.created_at.isoformat(),
        }
        for doc in rows
    ]
