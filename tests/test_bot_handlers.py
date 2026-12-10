from __future__ import annotations

from datetime import UTC, datetime

import pytest
from aiogram.types import Chat, Message
from aiogram.types import User as TgUser

from tgbot.bot.handlers.ai import cmd_ai
from tgbot.bot.handlers.common import cmd_help, cmd_id, cmd_start
from tgbot.config import Settings
from tgbot.db.models import Chat as DbChat
from tgbot.db.models import ChatSettings, User


class StubBot:
    def __init__(self) -> None:
        self.calls: list[object] = []

    async def __call__(self, method, request_timeout=None):
        self.calls.append(method)
        return Message(
            message_id=2,
            date=datetime.now(UTC),
            chat=Chat(id=1, type="private"),
            text="ok",
        )


def make_message(chat_type: str = "private", text: str = "/start") -> Message:
    chat = Chat(id=1, type=chat_type)
    return Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=chat,
        from_user=TgUser(id=10, is_bot=False, first_name="Test"),
        text=text,
    )


@pytest.mark.asyncio
async def test_start_private_sends_panel_shortcut(settings: Settings):
    bot = StubBot()
    message = make_message().as_(bot)
    user = User(id=1, tg_id=10, first_name="Test")
    await cmd_start(message, user, settings, None, False)
    assert len(bot.calls) == 1
    call = bot.calls[0]
    assert call.chat_id == 1
    assert call.reply_markup is not None
    assert call.reply_markup.inline_keyboard[0][0].url == settings.web_public_url


@pytest.mark.asyncio
async def test_start_in_group_returns_help(settings: Settings):
    bot = StubBot()
    message = make_message("supergroup").as_(bot)
    user = User(id=1, tg_id=10, first_name="Test")
    await cmd_start(message, user, settings, None, False)
    assert len(bot.calls) == 1
    assert "/help" in bot.calls[0].text


@pytest.mark.asyncio
async def test_help_and_id(settings: Settings):
    bot = StubBot()
    message = make_message(text="/help").as_(bot)
    user = User(id=1, tg_id=10, first_name="Test")
    await cmd_help(message, user)
    await cmd_id(message, user, None)
    assert len(bot.calls) == 2
    assert "10" in bot.calls[1].text
    assert "<code>" in bot.calls[1].text


@pytest.mark.asyncio
async def test_ai_usage_hint_is_html_escaped(settings: Settings):
    bot = StubBot()
    message = make_message(chat_type="supergroup", text="/ai").as_(bot)
    app_settings = Settings(
        _env_file=None,
        data_dir=".tmp/ai-hint",
        ai_enabled=True,
        ai_api_key="test-key",
        rag_enabled=False,
    )
    chat = DbChat(id=1, tg_id=-1001, type="supergroup", title="Test")
    chat_settings = ChatSettings(chat_id=1, ai={"enabled": True})
    await cmd_ai(message, bot, None, None, app_settings, chat, chat_settings, User(id=1, tg_id=10))
    assert len(bot.calls) == 1
    assert "&lt;вопрос&gt;" in bot.calls[0].text


@pytest.mark.asyncio
async def test_reply_to_bot_bypasses_reply_trigger_and_cooldown(monkeypatch, settings: Settings):
    from tgbot.bot.handlers import ai as ai_handlers

    bot_message = Message(
        message_id=2,
        date=datetime.now(UTC),
        chat=Chat(id=-1001, type="supergroup"),
        from_user=TgUser(id=999, is_bot=True, first_name="Bot"),
        text="previous",
    )
    message = Message(
        message_id=3,
        date=datetime.now(UTC),
        chat=Chat(id=-1001, type="supergroup"),
        from_user=TgUser(id=10, is_bot=False, first_name="Test"),
        text="ответ",
        reply_to_message=bot_message,
    )
    message = message.as_(StubBot())
    chat = DbChat(id=1, tg_id=-1001, type="supergroup", title="Test")
    chat_settings = ChatSettings(chat_id=1, ai={"enabled": True, "triggers": {"reply": False}})
    user = User(id=1, tg_id=10, first_name="Test")
    captured: dict = {}

    async def fake_generate(*args, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(ai_handlers, "_generate", fake_generate)
    app_settings = Settings(
        _env_file=None, data_dir=".tmp/reply-test", bot_username="testbot", rag_enabled=False
    )
    await ai_handlers.on_group_message(
        message, StubBot(), None, None, app_settings, chat, chat_settings, user
    )
    assert captured.get("force") is True


@pytest.mark.asyncio
async def test_bot_responds_to_name_but_not_substring(monkeypatch, settings: Settings):
    from tgbot.bot.handlers import ai as ai_handlers

    captured: list[str] = []
    forces: list[bool] = []

    async def fake_generate(*args, **kwargs):
        captured.append(args[7] if len(args) > 7 else kwargs.get("prompt", ""))
        forces.append(bool(kwargs.get("force")))

    monkeypatch.setattr(ai_handlers, "_generate", fake_generate)
    app_settings = Settings(
        _env_file=None,
        data_dir=".tmp/name-trigger",
        bot_username="unstoppable_W_bot",
        rag_enabled=False,
    )
    chat = DbChat(id=1, tg_id=-1001, type="supergroup", title="Test")
    chat_settings = ChatSettings(
        chat_id=1,
        ai={"enabled": True, "auto_reply": False, "triggers": {"name": "бот"}},
    )
    user = User(id=1, tg_id=10, first_name="Test")

    async def send(text: str):
        message = Message(
            message_id=10,
            date=datetime.now(UTC),
            chat=Chat(id=-1001, type="supergroup"),
            from_user=TgUser(id=10, is_bot=False, first_name="Test"),
            text=text,
        )
        await ai_handlers.on_group_message(
            message.as_(StubBot()), StubBot(), None, None, app_settings, chat, chat_settings, user
        )

    await send("работа сегодня")
    assert captured == []
    await send("бот, привет")
    assert len(captured) == 1
    assert forces == [True]


@pytest.mark.asyncio
async def test_text_moderation_commands_parse_target_and_duration(monkeypatch, settings: Settings):
    from tgbot.bot.handlers import moderation as moderation_handlers

    calls: list[dict] = []

    async def fake_mute(message, bot, session, app_settings, chat, user):
        calls.append({"text": message.text})

    monkeypatch.setattr(moderation_handlers, "cmd_mute", fake_mute)
    chat = DbChat(id=1, tg_id=-1001, type="supergroup", title="Test")
    chat_settings = ChatSettings(chat_id=1)
    user = User(id=1, tg_id=10, first_name="Admin")
    bot = StubBot()
    app_settings = Settings(_env_file=None, data_dir=".tmp/text-mod", rag_enabled=False)

    message = Message(
        message_id=20,
        date=datetime.now(UTC),
        chat=Chat(id=-1001, type="supergroup"),
        from_user=TgUser(id=10, is_bot=False, first_name="Admin"),
        text="бот, мут 7582401518 5",
    ).as_(bot)
    await moderation_handlers.on_text_moderation(
        message, bot, None, app_settings, chat, chat_settings, user, is_admin=True
    )
    assert calls == [{"text": "мут 7582401518 5"}]

    await moderation_handlers.on_text_moderation(
        message, bot, None, app_settings, chat, chat_settings, user, is_admin=False
    )
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_text_moderation_filter_does_not_swallow_chat():
    from tgbot.bot.handlers.moderation import TextModerationFilter

    chat = Chat(id=-1001, type="supergroup")

    def msg(text: str) -> Message:
        return Message(
            message_id=30,
            date=datetime.now(UTC),
            chat=chat,
            from_user=TgUser(id=10, is_bot=False, first_name="Test"),
            text=text,
        )

    flt = TextModerationFilter()
    assert await flt(msg("бот, привет")) is False
    assert await flt(msg("работа сегодня")) is False
    assert await flt(msg("мут 7582401518 5")) is True
    assert await flt(msg("бот, бан 7582401518 10")) is True
