from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from tgbot.config import Settings
from tgbot.db.models import AiChatState, Chat, ChatSettings, Message
from tgbot.services import ai_chat
from tgbot.services.ai import AIService
from tgbot.utils.time import now_utc


class FakeLLM:
    async def complete(self, messages, *, model, temperature=0.7, max_tokens=600):
        return "Кто сегодня на двух колёсах? Погнали обсуждать.", model, 10, 10, 1


class Bot:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def send_message(self, chat_id, text, **kwargs):
        self.messages.append({"chat_id": chat_id, "text": text, **kwargs})
        return SimpleNamespace(message_id=900)


@pytest.mark.asyncio
async def test_proactive_sends_and_reschedules(session, settings: Settings):
    chat = Chat(tg_id=-100800000020, type="supergroup", title="AI Chat")
    session.add(chat)
    await session.flush()
    chat_settings = ChatSettings(chat_id=chat.id)
    chat_settings.ai = {
        "enabled": True,
        "proactive_enabled": True,
        "proactive_frequency": "10h",
        "rudeness": 3,
    }
    session.add(chat_settings)
    session.add(Message(chat_id=chat.id, tg_message_id=1, role="user", text="Привет"))
    state = AiChatState(chat_id=chat.id, next_proactive_at=now_utc() - timedelta(seconds=1))
    session.add(state)
    await session.flush()

    ai_settings = settings.model_copy(update={"ai_api_key": "test-key"})
    ai = AIService(ai_settings)
    ai.llm = FakeLLM()  # type: ignore[assignment]
    bot = Bot()
    result = await ai_chat.maybe_send_proactive(bot, session, ai, chat, chat_settings)
    assert result["sent"] is True
    assert bot.messages[0]["chat_id"] == chat.tg_id
    assert state.next_proactive_at > now_utc()
    assert state.last_proactive_at is not None


@pytest.mark.asyncio
async def test_proactive_waits_without_activity(session, settings: Settings):
    chat = Chat(tg_id=-100800000021, type="supergroup", title="Quiet Chat")
    session.add(chat)
    await session.flush()
    chat_settings = ChatSettings(chat_id=chat.id)
    chat_settings.ai = {"enabled": True, "proactive_enabled": True}
    session.add(chat_settings)
    state = AiChatState(chat_id=chat.id, next_proactive_at=now_utc() - timedelta(seconds=1))
    session.add(state)
    await session.flush()

    ai_settings = settings.model_copy(update={"ai_api_key": "test-key"})
    ai = AIService(ai_settings)
    ai.llm = FakeLLM()  # type: ignore[assignment]
    bot = Bot()
    result = await ai_chat.maybe_send_proactive(bot, session, ai, chat, chat_settings)
    assert result["reason"] == "inactive"
    assert bot.messages == []


def test_rudeness_prompt_levels():
    from tgbot.services.ai import rudeness_prompt

    assert "вежлив" in rudeness_prompt(0)
    assert "борзый" in rudeness_prompt(5)
    assert rudeness_prompt(-5) == rudeness_prompt(0)
    assert rudeness_prompt(99) == rudeness_prompt(5)
