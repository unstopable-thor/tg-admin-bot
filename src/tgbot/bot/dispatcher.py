from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import ErrorEvent

from tgbot.bot.handlers import ai, callbacks, common, moderation, random, ranks, service, tagging
from tgbot.bot.middlewares import (
    ActivityMiddleware,
    ContextMiddleware,
    DbSessionMiddleware,
    GuardMiddleware,
)
from tgbot.config import Settings
from tgbot.context import AppContext
from tgbot.utils.text import escape_html

logger = logging.getLogger(__name__)


def create_bot(settings: Settings) -> Bot | None:
    if not settings.bot_token:
        return None
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )


def create_dispatcher(ctx: AppContext) -> Dispatcher:
    dp = Dispatcher()
    dp["ctx"] = ctx

    db_mw = DbSessionMiddleware(ctx)
    context_mw = ContextMiddleware(ctx)
    for observer in (dp.message, dp.callback_query, dp.chat_member, dp.my_chat_member, dp.message_reaction):
        observer.outer_middleware(db_mw)
        observer.outer_middleware(context_mw)

    dp.message.outer_middleware(ActivityMiddleware(ctx))
    dp.message.outer_middleware(GuardMiddleware(ctx))

    dp.include_router(common.router)
    dp.include_router(moderation.router)
    dp.include_router(tagging.router)
    dp.include_router(random.router)
    dp.include_router(ranks.router)
    dp.include_router(service.router)
    dp.include_router(callbacks.router)
    dp.include_router(ai.router)

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        logger.exception("Unhandled handler error: %s", event.exception)
        try:
            message = event.update.message
            if message is not None:
                await message.answer("⚠️ Произошла ошибка. Попробуйте позже.")
        except Exception:
            pass
        if ctx.settings.owners:
            try:
                bot = event.update.bot if hasattr(event.update, "bot") else ctx.bot
                if bot is not None:
                    await bot.send_message(
                        ctx.settings.owners[0],
                        f"⚠️ Ошибка в боте:\n<code>{escape_html(str(event.exception)[:800])}</code>",
                    )
            except Exception:
                pass
        return True

    return dp
