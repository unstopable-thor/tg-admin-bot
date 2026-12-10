from __future__ import annotations

from datetime import timedelta

import pytest

from tgbot.config import Settings
from tgbot.db.models import AiDigest, Chat, ChatSettings
from tgbot.services.ai import AIService
from tgbot.services.digests import DigestFacts, generator


class FakeLLM:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def complete(self, messages, *, model, temperature=0.7, max_tokens=600):
        self.messages = messages
        return "<b>Мото-новости</b>\nКоротко: новый мотоцикл.", model, 12, 20, 5


@pytest.mark.asyncio
async def test_generate_digest_uses_russian_facts_prompt(session, settings: Settings):
    chat = Chat(tg_id=-100800000010, type="supergroup", title="Digest Chat")
    session.add(chat)
    await session.flush()
    chat_settings = ChatSettings(chat_id=chat.id)
    chat_settings.ai = {"enabled": True, "daily_token_cap": 100000}
    session.add(chat_settings)
    digest = AiDigest(
        chat_id=chat.id,
        kind="moto_news",
        enabled=True,
        time_local="10:00",
        settings={"feeds": ["https://example.com/rss"], "max_items": 5},
    )
    session.add(digest)
    await session.flush()

    async def fake_facts(*_args, **_kwargs):
        return DigestFacts(
            kind="moto_news",
            date_label="10.12.2026",
            payload={"items": [{"title": "Новый мотоцикл", "url": "https://example.com/moto"}]},
            sources=[{"title": "Moto News", "url": "https://example.com"}],
        )

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(generator, "fetch_digest_facts", fake_facts)
    ai_settings = settings.model_copy(update={"ai_api_key": "test-key"})
    ai = AIService(ai_settings)
    fake_llm = FakeLLM()
    ai.llm = fake_llm  # type: ignore[assignment]
    try:
        result = await generator.generate_digest(session, ai, ai_settings, chat, digest, dry_run=True)
    finally:
        monkeypatch.undo()

    assert result["ok"] is True
    assert "Мото-новости" in result["content"]
    system = fake_llm.messages[0]["content"]
    assert "строго по-русски" in system
    assert "переводи" in system
    assert "фактическим" in fake_llm.messages[1]["content"]


@pytest.mark.asyncio
async def test_generate_digest_sends_and_marks_run(session, settings: Settings):
    chat = Chat(tg_id=-100800000011, type="supergroup", title="Digest Chat")
    session.add(chat)
    await session.flush()
    session.add(ChatSettings(chat_id=chat.id, ai={"enabled": True}))
    digest = AiDigest(chat_id=chat.id, kind="holidays", enabled=True, time_local="09:00")
    session.add(digest)
    await session.flush()

    async def fake_facts(*_args, **_kwargs):
        return DigestFacts(
            kind="holidays",
            date_label="10.12.2026",
            payload={"holidays": [], "official": False},
            sources=[],
        )

    class Bot:
        async def send_message(self, *args, **kwargs):
            from types import SimpleNamespace

            return SimpleNamespace(message_id=321)

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(generator, "fetch_digest_facts", fake_facts)
    ai_settings = settings.model_copy(update={"ai_api_key": "test-key"})
    ai = AIService(ai_settings)
    ai.llm = FakeLLM()  # type: ignore[assignment]
    try:
        result = await generator.generate_digest(session, ai, ai_settings, chat, digest, bot=Bot())
    finally:
        monkeypatch.undo()

    assert result["ok"] is True
    assert digest.last_status == "ok"
    assert digest.last_message_id == 321
    assert digest.last_run_local_date


@pytest.mark.asyncio
async def test_runner_processes_due_and_reschedules(monkeypatch, session, settings: Settings):
    from tgbot.services.digests import runner
    from tgbot.utils.time import now_utc

    chat = Chat(tg_id=-100800000030, type="supergroup", title="Runner Chat")
    session.add(chat)
    await session.flush()
    session.add(ChatSettings(chat_id=chat.id, ai={"enabled": True}))
    digest = AiDigest(
        chat_id=chat.id,
        kind="weather",
        enabled=True,
        time_local="07:00",
        next_run_at=now_utc() - timedelta(minutes=1),
    )
    session.add(digest)
    await session.flush()
    called = []

    async def fake_generate(*args, **kwargs):
        called.append(kwargs)
        return {"ok": True}

    monkeypatch.setattr(runner, "generate_digest", fake_generate)
    monkeypatch.setattr(runner, "is_due", lambda **kwargs: (True, now_utc()))
    monkeypatch.setattr(runner, "next_daily_run", lambda *args, **kwargs: now_utc() + timedelta(hours=1))
    result = await runner.process_due_digests(None, session, settings, None)  # type: ignore[arg-type]
    assert result["processed"] == 1
    assert called
    assert digest.next_run_at is not None
