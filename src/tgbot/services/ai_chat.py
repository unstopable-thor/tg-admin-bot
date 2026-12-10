from __future__ import annotations

from datetime import timedelta

from aiogram import Bot
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import AiChatState, Chat, ChatSettings, Message
from tgbot.services.ai import AIService, AIUnavailable, BudgetExceeded
from tgbot.services.common import merged_config
from tgbot.utils.time import now_utc

FREQUENCY_SECONDS: dict[str, int] = {
    "1h": 3600,
    "10h": 360,
    "30h": 120,
    "1min": 60,
}

PROACTIVE_PROMPT = (
    "Продолжи текущий разговор в чате: добавь короткую живую реплику по теме последних сообщений. "
    "Не повторяй чужие фразы, не задавай слишком много вопросов, не упоминай, что ты бот. "
    "Ответь только текстом сообщения, без пояснений."
)


async def get_state(session: AsyncSession, chat_id: int) -> AiChatState:
    state = await session.get(AiChatState, chat_id)
    if state is None:
        state = AiChatState(chat_id=chat_id)
        session.add(state)
        await session.flush()
    return state


async def reset_schedule(
    session: AsyncSession, chat: Chat, chat_settings: ChatSettings, *, reset: bool = True
) -> AiChatState:
    cfg = merged_config(chat_settings, "ai")
    state = await get_state(session, chat.id)
    if not cfg.enabled or not cfg.proactive_enabled:
        state.next_proactive_at = None
        return state
    interval = FREQUENCY_SECONDS.get(cfg.proactive_frequency, 3600)
    state.next_proactive_at = now_utc() + timedelta(seconds=interval if reset else 0)
    state.last_error = None
    return state


async def maybe_send_proactive(
    bot: Bot,
    session: AsyncSession,
    ai: AIService,
    chat: Chat,
    chat_settings: ChatSettings,
) -> dict:
    cfg = merged_config(chat_settings, "ai")
    state = await get_state(session, chat.id)
    if not cfg.enabled or not cfg.proactive_enabled:
        state.next_proactive_at = None
        return {"sent": False, "reason": "disabled"}
    now = now_utc()
    interval = FREQUENCY_SECONDS.get(cfg.proactive_frequency, 3600)
    if state.next_proactive_at is None:
        state.next_proactive_at = now + timedelta(seconds=interval)
        return {"sent": False, "reason": "scheduled"}
    if state.next_proactive_at > now:
        return {"sent": False, "reason": "not_due"}
    if not ai.available:
        state.next_proactive_at = now + timedelta(minutes=5)
        state.last_error = "AI не настроен"
        return {"sent": False, "reason": "unavailable"}
    if cfg.proactive_only_when_active:
        last_user = (
            await session.execute(
                select(func.max(Message.created_at)).where(
                    Message.chat_id == chat.id, Message.role != "assistant"
                )
            )
        ).scalar_one_or_none()
        window = max(5, cfg.proactive_active_window_minutes)
        if last_user is None or last_user < now - timedelta(minutes=window):
            state.next_proactive_at = now + timedelta(minutes=5)
            return {"sent": False, "reason": "inactive"}

    try:
        result = await ai.generate_reply(
            session,
            chat,
            chat_settings,
            None,
            PROACTIVE_PROMPT,
        )
    except BudgetExceeded as exc:
        state.next_proactive_at = now + timedelta(hours=1)
        state.last_error = f"AI budget: {exc}"[:1000]
        return {"sent": False, "reason": "budget"}
    except AIUnavailable as exc:
        state.next_proactive_at = now + timedelta(minutes=15)
        state.last_error = str(exc)[:1000]
        return {"sent": False, "reason": "unavailable"}
    except Exception as exc:  # noqa: BLE001 - worker must survive
        state.next_proactive_at = now + timedelta(minutes=5)
        state.last_error = str(exc)[:1000]
        return {"sent": False, "reason": "error"}

    text = (result.text or "").strip()
    if not text:
        state.next_proactive_at = now + timedelta(minutes=5)
        state.last_error = "AI вернул пустой ответ"
        return {"sent": False, "reason": "empty"}
    try:
        sent = await bot.send_message(
            chat.tg_id,
            text[:4096],
            parse_mode=None,
            disable_web_page_preview=True,
        )
    except Exception as exc:  # noqa: BLE001
        state.next_proactive_at = now + timedelta(minutes=5)
        state.last_error = str(exc)[:1000]
        return {"sent": False, "reason": "telegram"}

    session.add(
        Message(
            chat_id=chat.id,
            tg_message_id=sent.message_id,
            role="assistant",
            text=text[:4000],
            media={},
        )
    )
    interval = FREQUENCY_SECONDS.get(cfg.proactive_frequency, 3600)
    state.next_proactive_at = now + timedelta(seconds=interval)
    state.last_proactive_at = now
    state.last_error = None
    state.failed_attempts = 0
    await session.flush()
    return {"sent": True, "message_id": sent.message_id}
