from __future__ import annotations

from datetime import UTC, datetime

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    DeleteMessage,
    GetChatAdministrators,
    GetChatMember,
    GetMe,
    GetUserProfilePhotos,
    RestrictChatMember,
    SendMessage,
)
from aiogram.types import (
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    Message,
    Update,
    UserProfilePhotos,
)
from aiogram.types import User as TgUser

from tgbot.bot.dispatcher import create_dispatcher
from tgbot.config import Settings
from tgbot.context import AppContext
from tgbot.services.ai import AIService
from tgbot.services.rag import RagService
from tgbot.services.seed import seed_globals
from tgbot.services.userbot import UserbotManager


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[object] = []

    async def make_request(self, bot, method, timeout=None):  # type: ignore[no-untyped-def]
        self.calls.append(method)
        if isinstance(method, GetMe):
            return TgUser(id=999, is_bot=True, first_name="Bot", username="testbot")
        if isinstance(method, SendMessage):
            return Message(
                message_id=100 + len(self.calls),
                date=datetime.now(UTC),
                chat=Chat(id=method.chat_id, type="supergroup"),
                text=method.text,
            )
        if isinstance(method, GetChatMember):
            return ChatMemberMember(user=TgUser(id=method.user_id, is_bot=False, first_name="Member"))
        if isinstance(method, GetChatAdministrators):
            return []
        if isinstance(method, GetUserProfilePhotos):
            return UserProfilePhotos(total_count=1, photos=[])
        if isinstance(method, (RestrictChatMember, DeleteMessage)):
            return True
        return True

    async def stream_content(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        yield b""

    async def close(self) -> None:
        return None


def make_update(update_id: int, text: str, chat_type: str = "private") -> Update:
    return Update(
        update_id=update_id,
        message=Message(
            message_id=update_id,
            date=datetime.now(UTC),
            chat=Chat(id=10, type=chat_type),
            from_user=TgUser(id=10, is_bot=False, first_name="Tester"),
            text=text,
        ),
    )


@pytest.mark.asyncio
async def test_dispatcher_start_help_and_id(database, session, settings: Settings):
    await seed_globals(session, settings)
    await session.commit()
    ctx = AppContext(
        settings=settings,
        db=database,
        ai=AIService(settings),
        rag=RagService(settings),
        userbot=UserbotManager(settings),
    )
    dispatcher = create_dispatcher(ctx)
    fake = FakeSession()
    bot = Bot(token="123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi", session=fake)
    actor = TgUser(id=10, is_bot=False, first_name="Admin")
    newbie = TgUser(id=20, is_bot=False, first_name="Newbie", username="newbie")
    updated = ChatMemberUpdated(
        chat=Chat(id=-100123456789, type="supergroup", title="Join Test"),
        from_user=actor,
        date=datetime.now(UTC),
        old_chat_member=ChatMemberLeft(user=newbie),
        new_chat_member=ChatMemberMember(user=newbie),
        invite_link=None,
    )
    try:
        await dispatcher.feed_update(bot, make_update(1, "/start"))
        await dispatcher.feed_update(bot, make_update(2, "/help"))
        await dispatcher.feed_update(bot, make_update(3, "/id"))
        await dispatcher.feed_update(bot, make_update(4, "/ai привет"))
        await dispatcher.feed_update(bot, make_update(5, "/ai"))
        await dispatcher.feed_update(bot, Update(update_id=20, chat_member=updated))
    finally:
        await bot.session.close()

    sent = [call for call in fake.calls if isinstance(call, SendMessage)]
    assert len(sent) == 6
    assert sent[0].reply_markup is not None
    assert "/ai" in sent[1].text
    assert "<code>10</code>" in sent[2].text
    assert "AI не настроен" in sent[3].text
    assert "AI не настроен" in sent[4].text
    assert "Newbie" in sent[5].text
    assert "Join Test" in sent[5].text
