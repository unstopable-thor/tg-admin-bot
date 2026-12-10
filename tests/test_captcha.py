from __future__ import annotations

from datetime import UTC, datetime

import pytest
from aiogram.types import Chat as TgChat
from aiogram.types import Message

from tgbot.config import Settings
from tgbot.db.models import Chat, ChatMember, ChatSettings, User
from tgbot.services import captcha
from tgbot.services.captcha import _build_challenge


class BotStub:
    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.restrictions: list[dict] = []
        self.edits: list[str] = []
        self.banned: list[int] = []

    async def send_message(self, chat_id: int, text: str, **kwargs):
        self.messages.append({"chat_id": chat_id, "text": text, **kwargs})
        return Message(
            message_id=50,
            date=datetime.now(UTC),
            chat=TgChat(id=chat_id, type="supergroup"),
            text=text,
        )

    async def restrict_chat_member(self, chat_id: int, user_id: int, **kwargs):
        self.restrictions.append({"chat_id": chat_id, "user_id": user_id, **kwargs})
        return True

    async def edit_message_text(self, text: str, **kwargs):
        self.edits.append(text)
        return True

    async def ban_chat_member(self, chat_id: int, user_id: int, **kwargs):
        self.banned.append(user_id)
        return True

    async def unban_chat_member(self, chat_id: int, user_id: int, **kwargs):
        return True


@pytest.mark.asyncio
async def test_captcha_create_solve_and_wrong_attempt(session, settings: Settings):
    chat = Chat(tg_id=-100800000002, type="supergroup", title="Captcha")
    session.add(chat)
    await session.flush()
    chat_settings = ChatSettings(chat_id=chat.id)
    chat_settings.captcha = {
        "enabled": True,
        "timeout_seconds": 300,
        "attempts": 3,
        "action": "kick",
        "mode": "emoji",
        "restrict_on_join": True,
    }
    session.add(chat_settings)
    await session.flush()
    user = User(tg_id=800000200, first_name="Human")
    session.add(user)
    await session.flush()
    member = ChatMember(chat_id=chat.id, user_id=user.id)
    session.add(member)
    await session.flush()

    bot = BotStub()
    challenge = await captcha.create_captcha(bot, session, chat, chat_settings, user, member)
    assert challenge is not None
    assert bot.restrictions and bot.restrictions[0]["user_id"] == user.tg_id
    assert bot.messages and bot.messages[0]["reply_markup"] is not None
    assert len(challenge.options) == 4

    wrong = (challenge.correct_index + 1) % 4
    result = await captcha.handle_captcha_callback(
        bot, session, chat, chat_settings, user, challenge.id, wrong
    )
    assert result["ok"] is False
    assert result["reason"] == "wrong"
    assert challenge.attempts == 1

    solved = await captcha.handle_captcha_callback(
        bot, session, chat, chat_settings, user, challenge.id, challenge.correct_index
    )
    assert solved["ok"] is True
    assert challenge.status == "solved"
    assert any("Проверка пройдена" in text for text in bot.edits)


def test_human_button_captcha_mode():
    prompt, options, index = _build_challenge("button")
    assert "человек" in prompt
    assert options == ["✅ Я не бот"]
    assert index == 0
