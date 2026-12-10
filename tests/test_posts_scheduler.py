from __future__ import annotations

from datetime import datetime

import pytest
from aiogram.types import Chat as TgChat
from aiogram.types import Message
from sqlalchemy import select

from tgbot.config import Settings
from tgbot.db.models import Chat, ChatSettings, PostDelivery, PostTarget, ScheduledPost
from tgbot.services import posts
from tgbot.utils.time import now_utc


class StubBot:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_message(self, chat_id: int, text: str, **kwargs):
        self.sent.append({"chat_id": chat_id, "text": text, **kwargs})
        return Message(
            message_id=100 + len(self.sent),
            date=datetime.now(),
            chat=TgChat(id=chat_id, type="supergroup"),
            text=text,
        )


@pytest.mark.asyncio
async def test_once_post_is_sent_and_marked(session, settings: Settings):
    chat = Chat(tg_id=-100900000001, type="supergroup", title="Posts")
    session.add(chat)
    await session.flush()
    session.add(ChatSettings(chat_id=chat.id))
    post = ScheduledPost(
        title="Once",
        content_html="<b>Hello</b>",
        schedule_kind="once",
        run_at=datetime(2030, 1, 1, 10, 0),
        next_run_at=datetime(2020, 1, 1, 10, 0),
        status="scheduled",
        catch_up_minutes=10_000_000,
        is_active=True,
    )
    session.add(post)
    await session.flush()
    session.add(PostTarget(post_id=post.id, chat_id=chat.id))
    await session.flush()

    bot = StubBot()
    result = await posts.process_due_posts(bot, session, settings=settings)
    assert result["processed"] == 1
    assert len(bot.sent) == 1
    assert bot.sent[0]["chat_id"] == chat.tg_id
    assert post.status == "sent"
    delivery = (await session.execute(select(PostDelivery))).scalar_one()
    assert delivery.status == "sent"


@pytest.mark.asyncio
async def test_interval_post_recomputes_next_run(session, settings: Settings):
    chat = Chat(tg_id=-100900000002, type="supergroup", title="Interval")
    session.add(chat)
    await session.flush()
    session.add(ChatSettings(chat_id=chat.id))
    post = ScheduledPost(
        title="Every hour",
        content_html="tick",
        schedule_kind="interval",
        interval_seconds=3600,
        run_at=datetime(2020, 1, 1, 0, 0),
        next_run_at=datetime(2020, 1, 1, 1, 0),
        status="scheduled",
        catch_up_minutes=10_000_000,
        is_active=True,
    )
    session.add(post)
    await session.flush()
    session.add(PostTarget(post_id=post.id, chat_id=chat.id))
    await session.flush()

    bot = StubBot()
    await posts.process_due_posts(bot, session, settings=settings)
    assert len(bot.sent) == 1
    assert post.status == "scheduled"
    assert post.next_run_at is not None
    assert post.next_run_at > now_utc()


@pytest.mark.asyncio
async def test_missed_post_is_not_sent_after_catch_up(session, settings: Settings):
    chat = Chat(tg_id=-100900000003, type="supergroup", title="Late")
    session.add(chat)
    await session.flush()
    session.add(ChatSettings(chat_id=chat.id))
    post = ScheduledPost(
        title="Late",
        content_html="late",
        schedule_kind="once",
        run_at=datetime(2020, 1, 1, 10, 0),
        next_run_at=datetime(2020, 1, 1, 10, 0),
        status="scheduled",
        catch_up_minutes=1,
        is_active=True,
    )
    session.add(post)
    await session.flush()
    session.add(PostTarget(post_id=post.id, chat_id=chat.id))
    await session.flush()
    bot = StubBot()
    await posts.process_due_posts(bot, session, settings=settings)
    assert bot.sent == []
    assert post.status == "missed"
