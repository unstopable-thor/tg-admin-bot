from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from aiogram import Bot, Dispatcher

from tgbot.config import Settings
from tgbot.db.session import Database
from tgbot.services.ai import AIService
from tgbot.services.rag import RagService
from tgbot.services.userbot import UserbotManager


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    async def publish(self, event: str, data: dict[str, Any] | None = None) -> None:
        payload = {"event": event, "data": data or {}}
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(payload)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass


@dataclass
class AppContext:
    settings: Settings
    db: Database
    ai: AIService
    rag: RagService
    userbot: UserbotManager
    events: EventBus = field(default_factory=EventBus)
    bot: Bot | None = None
    dispatcher: Dispatcher | None = None
    polling_task: asyncio.Task | None = None
    polling_active: bool = False
    polling_conflict: bool = False
    background_tasks: list[asyncio.Task] = field(default_factory=list)
