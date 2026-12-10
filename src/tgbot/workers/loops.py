from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.context import AppContext
from tgbot.db.models import Chat, Season
from tgbot.services import activity, ai_chat, captcha, inactivity, jobs, posts
from tgbot.services.antiflood import tracker
from tgbot.services.backup import write_scheduled_backup
from tgbot.services.common import get_chat_settings
from tgbot.services.digests.runner import process_due_digests
from tgbot.services.gamification import close_season
from tgbot.utils.time import now_utc

logger = logging.getLogger(__name__)


async def _loop(
    db,
    name: str,
    interval: float,
    func: Callable[[AsyncSession], Awaitable[None]],
    *,
    initial: float,
) -> None:
    await asyncio.sleep(initial)
    while True:
        try:
            async with db.session() as session:
                await func(session)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - loops must survive failures
            logger.exception("Background loop %s failed", name)
        await asyncio.sleep(interval)


def start_background_tasks(ctx: AppContext) -> list[asyncio.Task]:
    async def posts_loop(session: AsyncSession) -> None:
        if ctx.bot is not None:
            await posts.process_due_posts(ctx.bot, session, settings=ctx.settings)

    async def jobs_loop(session: AsyncSession) -> None:
        await jobs.process_jobs(
            ctx.bot,
            session,
            ctx.settings,
            ai=ctx.ai,
            rag=ctx.rag,
            event_sink=ctx.events.publish,
            userbot=ctx.userbot,
        )

    async def captcha_loop(session: AsyncSession) -> None:
        if ctx.bot is not None:
            await captcha.expire_captchas(ctx.bot, session)

    async def inactivity_loop(session: AsyncSession) -> None:
        if ctx.bot is not None:
            await inactivity.sweep_all(ctx.bot, session, userbot=ctx.userbot)

    async def retention_loop(session: AsyncSession) -> None:
        removed = await activity.purge_old_messages(session, ctx.settings.messages_retention_days)
        if removed:
            logger.info("Purged %s old messages", removed)

    async def seasons_loop(session: AsyncSession) -> None:
        seasons = (
            await session.execute(select(Season).where(Season.status == "active", Season.ends_at < now_utc()))
        ).scalars()
        for season in seasons:
            winners = await close_season(session, season)
            if ctx.bot is not None and winners:
                chat = await session.get(Chat, season.chat_id)
                if chat is not None:
                    try:
                        await ctx.bot.send_message(
                            chat.tg_id,
                            f"🏁 Сезон «{season.name}» завершён! Поздравляем победителей.",
                        )
                    except Exception:
                        pass

    async def antiflood_loop(session: AsyncSession) -> None:
        tracker.cleanup()

    async def backup_loop(session: AsyncSession) -> None:
        await asyncio.to_thread(write_scheduled_backup, ctx.settings, keep=ctx.settings.backup_keep)

    async def userbot_loop(session: AsyncSession) -> None:
        if ctx.settings.userbot_configured and not ctx.userbot.available:
            await ctx.userbot.start(session)

    async def digests_loop(session: AsyncSession) -> None:
        if ctx.bot is not None:
            await process_due_digests(ctx.bot, session, ctx.settings, ctx.ai)

    async def ai_conversation_loop(session: AsyncSession) -> None:
        if ctx.bot is None:
            return
        chats = list(
            (
                await session.execute(select(Chat).where(Chat.is_active.is_(True), Chat.type != "private"))
            ).scalars()
        )
        for chat in chats:
            chat_settings = await get_chat_settings(session, chat.id)
            await ai_chat.maybe_send_proactive(ctx.bot, session, ctx.ai, chat, chat_settings)

    tasks = [
        asyncio.create_task(_loop(ctx.db, "posts", 5.0, posts_loop, initial=3.0)),
        asyncio.create_task(_loop(ctx.db, "jobs", 2.0, jobs_loop, initial=2.0)),
        asyncio.create_task(_loop(ctx.db, "digests", 30.0, digests_loop, initial=10.0)),
        asyncio.create_task(_loop(ctx.db, "ai_chat", 15.0, ai_conversation_loop, initial=20.0)),
        asyncio.create_task(_loop(ctx.db, "captcha", 30.0, captcha_loop, initial=15.0)),
        asyncio.create_task(_loop(ctx.db, "inactivity", 3600.0, inactivity_loop, initial=120.0)),
        asyncio.create_task(_loop(ctx.db, "retention", 3600.0, retention_loop, initial=300.0)),
        asyncio.create_task(_loop(ctx.db, "seasons", 3600.0, seasons_loop, initial=300.0)),
        asyncio.create_task(_loop(ctx.db, "antiflood", 600.0, antiflood_loop, initial=120.0)),
        asyncio.create_task(_loop(ctx.db, "backup", 86400.0, backup_loop, initial=600.0)),
        asyncio.create_task(_loop(ctx.db, "userbot", 120.0, userbot_loop, initial=30.0)),
    ]
    ctx.background_tasks = tasks
    return tasks


async def stop_background_tasks(tasks: list[asyncio.Task]) -> None:
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
