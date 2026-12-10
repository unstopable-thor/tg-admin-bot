from __future__ import annotations

from datetime import UTC, datetime

import pytest
from aiogram.types import Chat as TgChat
from aiogram.types import Message

from tgbot.config import Settings
from tgbot.db.models import Chat, ChatMember, ChatSettings, User
from tgbot.services import links
from tgbot.services.antiflood import AntiFloodTracker


class BotStub:
    def __init__(self) -> None:
        self.deleted: list[tuple[int, int]] = []

    async def delete_message(self, chat_id: int, message_id: int):
        self.deleted.append((chat_id, message_id))
        return True


def make_message(text: str) -> Message:
    return Message(
        message_id=42,
        date=datetime.now(UTC),
        chat=TgChat(id=-100800000003, type="supergroup"),
        text=text,
    )


async def seed_rule_chat(session, settings: Settings):
    chat = Chat(tg_id=-100800000003, type="supergroup", title="Rules")
    session.add(chat)
    await session.flush()
    chat_settings = ChatSettings(chat_id=chat.id)
    session.add(chat_settings)
    await session.flush()
    user = User(tg_id=800000300, first_name="Spammer")
    session.add(user)
    await session.flush()
    member = ChatMember(chat_id=chat.id, user_id=user.id)
    session.add(member)
    await session.flush()
    return chat, chat_settings, user, member


@pytest.mark.asyncio
async def test_link_filter_deletes_and_warns(session, settings: Settings):
    chat, chat_settings, user, member = await seed_rule_chat(session, settings)
    chat_settings.link_policy = {
        "enabled": True,
        "action": "delete_warn",
        "allow_domains": ["good.com"],
        "block_invites": True,
        "block_forwarded": False,
        "bypass_ranks": [],
        "mute_minutes": 10,
        "warn_text": "No links",
    }
    bot = BotStub()
    result = await links.enforce_links(
        bot, session, chat, chat_settings, user, member, make_message("buy at https://evil.com")
    )
    assert result["ok"] is False
    assert bot.deleted == [(chat.tg_id, 42)]
    assert member.warnings_count == 1
    assert member.warnings_count == 1

    allowed = await links.enforce_links(
        bot, session, chat, chat_settings, user, member, make_message("see https://good.com/page")
    )
    assert allowed["ok"] is True
    assert len(bot.deleted) == 1


@pytest.mark.asyncio
async def test_stopword_filter(session, settings: Settings):
    chat, chat_settings, user, member = await seed_rule_chat(session, settings)
    chat_settings.stopwords = ["spam"]
    bot = BotStub()
    result = await links.enforce_stopwords(
        bot, session, chat, chat_settings, user, member, make_message("This is SPAM")
    )
    assert result["ok"] is False
    assert result["matched"] == "spam"
    assert bot.deleted
    assert member.warnings_count == 1


def test_antiflood_tracker_detects_rate_and_duplicates():
    tracker = AntiFloodTracker()
    for index in range(4):
        violation = tracker.check(
            chat_id=1,
            user_id=1,
            text=f"message {index}",
            mentions_count=0,
            window_seconds=10,
            max_messages=3,
            duplicate_count=3,
            duplicate_window_seconds=60,
            max_mentions=5,
            now=100.0 + index,
        )
        if index == 3:
            assert violation is not None
            assert violation.kind == "rate"

    duplicates = AntiFloodTracker()
    for index in range(3):
        violation = duplicates.check(
            chat_id=2,
            user_id=2,
            text="same",
            mentions_count=0,
            window_seconds=10,
            max_messages=10,
            duplicate_count=3,
            duplicate_window_seconds=60,
            max_mentions=5,
            now=200.0 + index,
        )
    assert violation is not None
    assert violation.kind == "duplicate"
