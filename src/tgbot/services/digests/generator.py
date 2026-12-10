from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.models import AiDigest, Chat
from tgbot.schemas.digests import DigestSettings, default_digest_settings
from tgbot.services.ai import AIService, AIUnavailable, BudgetExceeded
from tgbot.services.digests import DigestFacts, DigestUnavailable, ensure_kind
from tgbot.services.digests.feeds import fetch_feeds
from tgbot.services.digests.holidays import fetch_holidays
from tgbot.services.digests.traffic import fetch_traffic
from tgbot.services.digests.weather import fetch_weather
from tgbot.utils.text import sanitize_telegram_html, truncate
from tgbot.utils.time import local_day, now_utc


async def fetch_digest_facts(
    kind: str,
    digest: AiDigest,
    app_settings: Settings,
    *,
    now: datetime | None = None,
) -> DigestFacts:
    ensure_kind(kind)
    cfg = DigestSettings.model_validate(digest.settings or default_digest_settings(kind).model_dump())
    when = now or now_utc()
    if kind == "weather":
        return await fetch_weather(cfg.cities, when=when)
    if kind == "traffic":
        if not app_settings.yandex_traffic_key:
            raise DigestUnavailable("YANDEX_TRAFFIC_KEY не настроен")
        return await fetch_traffic(app_settings.yandex_traffic_key, when=when)
    if kind == "holidays":
        day = local_day(when, digest.timezone)
        return await fetch_holidays(day, when=when)
    if kind in {"moto_news", "world_news"}:
        feeds = cfg.feeds or default_digest_settings(kind).feeds
        return await fetch_feeds(
            feeds,
            max_items=cfg.max_items,
            hours=24,
            kind=kind,
        )
    raise DigestUnavailable("Неизвестный тип дайджеста")


async def generate_digest(
    session: AsyncSession,
    ai: AIService,
    app_settings: Settings,
    chat: Chat,
    digest: AiDigest,
    *,
    dry_run: bool = False,
    bot: Bot | None = None,
    mark_run: bool = True,
) -> dict[str, Any]:
    cfg = DigestSettings.model_validate(digest.settings or default_digest_settings(digest.kind).model_dump())
    try:
        facts = await fetch_digest_facts(digest.kind, digest, app_settings)
        result = await ai.generate_daily_digest(
            session,
            chat,
            await _chat_settings(session, chat.id),
            facts,
            custom_prompt=cfg.custom_prompt,
        )
    except DigestUnavailable as exc:
        status = "not_configured" if "не настроен" in str(exc) else "error"
        digest.last_status = status
        digest.last_error = str(exc)[:1000]
        return {"ok": False, "reason": str(exc), "status": status}
    except BudgetExceeded as exc:
        digest.last_status = "error"
        digest.last_error = f"AI budget: {exc}"[:1000]
        return {"ok": False, "reason": str(exc), "status": "error"}
    except AIUnavailable as exc:
        digest.last_status = "error"
        digest.last_error = str(exc)[:1000]
        return {"ok": False, "reason": str(exc), "status": "error"}

    content = truncate(sanitize_telegram_html(result.text), 4096).strip()
    if not content:
        digest.last_status = "error"
        digest.last_error = "AI вернул пустой пост"
        return {"ok": False, "reason": "empty", "status": "error"}
    if dry_run:
        return {
            "ok": True,
            "content": content,
            "tokens_in": result.tokens_in,
            "tokens_out": result.tokens_out,
        }
    if bot is None:
        digest.last_status = "error"
        digest.last_error = "Бот не запущен"
        return {"ok": False, "reason": "bot_unavailable", "status": "error"}

    target_id = digest.target_chat_id or chat.id
    target = await session.get(Chat, target_id)
    if target is None:
        digest.last_status = "error"
        digest.last_error = "Целевой чат не найден"
        return {"ok": False, "reason": "target_not_found", "status": "error"}
    try:
        message = await bot.send_message(
            target.tg_id,
            content,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    except TelegramAPIError as exc:
        digest.last_status = "error"
        digest.last_error = str(exc)[:1000]
        return {"ok": False, "reason": str(exc), "status": "error"}

    digest.last_status = "ok"
    digest.last_error = None
    digest.last_content = content
    digest.last_message_id = message.message_id
    if mark_run:
        digest.last_run_at = now_utc()
        digest.last_run_local_date = (
            now_utc().replace(tzinfo=UTC).astimezone(ZoneInfo(digest.timezone)).strftime("%Y-%m-%d")
        )
    return {
        "ok": True,
        "content": content,
        "message_id": message.message_id,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
    }


async def _chat_settings(session: AsyncSession, chat_id: int):
    from tgbot.services.common import get_chat_settings

    return await get_chat_settings(session, chat_id)
