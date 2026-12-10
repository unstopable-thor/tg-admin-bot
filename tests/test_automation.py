from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from aiogram.types import Chat as TgChat
from aiogram.types import Message

from tgbot.config import Settings
from tgbot.db.models import Chat, ChatMember, ChatSettings, User
from tgbot.services import inactivity, tagging
from tgbot.utils.time import now_utc


class BotStub:
    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.banned: list[tuple[int, int]] = []
        self.unbanned: list[tuple[int, int]] = []

    async def send_message(self, chat_id: int, text: str, **kwargs):
        self.messages.append({"chat_id": chat_id, "text": text, **kwargs})
        return Message(
            message_id=100 + len(self.messages),
            date=datetime.now(UTC),
            chat=TgChat(id=chat_id, type="supergroup"),
            text=text,
        )

    async def get_chat_administrators(self, chat_id: int):
        return []

    async def ban_chat_member(self, chat_id: int, user_id: int, **kwargs):
        self.banned.append((chat_id, user_id))
        return True

    async def unban_chat_member(self, chat_id: int, user_id: int, **kwargs):
        self.unbanned.append((chat_id, user_id))
        return True


async def seed_chat(session, settings: Settings) -> tuple[Chat, ChatSettings]:
    chat = Chat(tg_id=-100800000001, type="supergroup", title="Automation")
    session.add(chat)
    await session.flush()
    chat_settings = ChatSettings(chat_id=chat.id)
    session.add(chat_settings)
    await session.flush()
    return chat, chat_settings


@pytest.mark.asyncio
async def test_tag_broadcast_batches(session, settings: Settings):
    chat, chat_settings = await seed_chat(session, settings)
    chat_settings.tagging = {
        "active_days": 7,
        "batch_size": 2,
        "delay_ms": 300,
        "max_messages": 10,
    }
    members = []
    for index in range(5):
        user = User(tg_id=800000000 + index, first_name=f"User{index}", username=f"user{index}")
        session.add(user)
        await session.flush()
        member = ChatMember(chat_id=chat.id, user_id=user.id, last_activity_at=now_utc())
        session.add(member)
        members.append((member, user))
    await session.flush()
    bot = BotStub()
    progress: list[tuple[int, int]] = []

    async def on_progress(done: int, total: int) -> None:
        progress.append((done, total))

    result = await tagging.broadcast_mentions(
        bot, session, chat, chat_settings, members, text="Hello", on_progress=on_progress
    )
    assert result["sent"] == 3
    assert len(bot.messages) == 3
    assert all("@user" in message["text"] for message in bot.messages)
    assert len(progress) == 3
    assert progress[-1][1] == 3


@pytest.mark.asyncio
async def test_inactivity_warns_then_removes(session, settings: Settings):
    chat, chat_settings = await seed_chat(session, settings)
    chat_settings.inactivity = {
        "enabled": True,
        "active_days": 1,
        "warn_after_days": 2,
        "remove_after_days": 3,
        "action": "kick",
        "dm": True,
        "public_warning": False,
        "exempt_admins": True,
        "exempt_whitelist": True,
        "exempt_ranks": [],
    }
    user = User(tg_id=800000100, first_name="Silent")
    session.add(user)
    await session.flush()
    member = ChatMember(
        chat_id=chat.id,
        user_id=user.id,
        status="member",
        last_activity_at=now_utc() - timedelta(days=10),
        joined_at=now_utc() - timedelta(days=60),
    )
    session.add(member)
    await session.flush()
    bot = BotStub()
    now = now_utc()

    first = await inactivity.sweep_chat(bot, session, chat, chat_settings, now=now)
    assert first["warned"] == 1
    assert first["removed"] == 0
    assert member.inactivity_warned_at is not None
    assert any("не проявляли активность" in message["text"] for message in bot.messages)

    second = await inactivity.sweep_chat(bot, session, chat, chat_settings, now=now + timedelta(days=4))
    assert second["removed"] == 1
    assert bot.banned and bot.unbanned
    assert member.status == "left"
