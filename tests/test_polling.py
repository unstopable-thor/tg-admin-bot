from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramConflictError
from aiogram.methods import GetUpdates

from tgbot.app import _poll_loop
from tgbot.config import Settings
from tgbot.context import AppContext


class FakeBot:
    def __init__(self, conflict: bool = False) -> None:
        self.conflict = conflict
        self.requests: list[dict] = []

    async def get_updates(self, **kwargs):
        self.requests.append(kwargs)
        if self.conflict:
            raise TelegramConflictError(GetUpdates(), "Conflict")
        return [SimpleNamespace(update_id=7)]


class FakeDispatcher:
    def __init__(self) -> None:
        self.handled: list[int] = []

    def resolve_used_update_types(self) -> list[str]:
        return ["message"]

    async def feed_update(self, bot, update) -> None:
        self.handled.append(update.update_id)
        raise asyncio.CancelledError


@pytest.mark.asyncio
async def test_poll_loop_stops_on_conflict(settings: Settings):
    ctx = AppContext(
        settings=settings,
        db=None,
        ai=None,
        rag=None,
        userbot=None,
        bot=FakeBot(conflict=True),
        dispatcher=FakeDispatcher(),
    )
    await _poll_loop(ctx)
    assert ctx.polling_conflict is True


@pytest.mark.asyncio
async def test_poll_loop_feeds_update(settings: Settings):
    dispatcher = FakeDispatcher()
    ctx = AppContext(
        settings=settings,
        db=None,
        ai=None,
        rag=None,
        userbot=None,
        bot=FakeBot(),
        dispatcher=dispatcher,
    )
    with pytest.raises(asyncio.CancelledError):
        await _poll_loop(ctx)
    assert dispatcher.handled == [7]
