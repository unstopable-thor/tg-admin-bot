from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from tgbot.bot.dispatcher import create_bot, create_dispatcher
from tgbot.config import Settings, get_settings
from tgbot.context import AppContext
from tgbot.db.session import Database
from tgbot.services.ai import AIService
from tgbot.services.rag import RagService
from tgbot.services.seed import seed_all, seed_globals
from tgbot.services.userbot import UserbotManager
from tgbot.web.api import api_router

logger = logging.getLogger(__name__)


async def _setup_bot_commands(bot) -> None:
    from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeDefault

    commands = [
        BotCommand(command="start", description="Запуск и приветствие"),
        BotCommand(command="help", description="Помощь по командам"),
        BotCommand(command="id", description="Показать Telegram ID"),
        BotCommand(command="settings", description="Настройки чата"),
        BotCommand(command="warn", description="Предупреждение участнику"),
        BotCommand(command="mute", description="Мут участнику"),
        BotCommand(command="unmute", description="Снять мут"),
        BotCommand(command="ban", description="Забанить участника"),
        BotCommand(command="unban", description="Разбанить"),
        BotCommand(command="kick", description="Исключить участника"),
        BotCommand(command="tag", description="Тегнуть участников"),
        BotCommand(command="random", description="Рандомайзер"),
        BotCommand(command="me", description="Карточка профиля"),
        BotCommand(command="rank", description="Мой ранг"),
        BotCommand(command="top", description="Топ участников"),
        BotCommand(command="stats", description="Статистика чата"),
        BotCommand(command="achievements", description="Достижения"),
        BotCommand(command="streak", description="Серия активности"),
        BotCommand(command="season", description="Сезон"),
        BotCommand(command="shop", description="Магазин наград"),
        BotCommand(command="redeem", description="Купить награду"),
        BotCommand(command="rep", description="Повысить репутацию"),
        BotCommand(command="ai", description="Спросить AI"),
        BotCommand(command="summary", description="Выжимка чата"),
        BotCommand(command="ping", description="Проверка связи"),
    ]
    try:
        await bot.set_my_commands(commands, scope=BotCommandScopeDefault())
        await bot.set_my_commands(commands, scope=BotCommandScopeAllGroupChats())
    except Exception:  # noqa: BLE001 - optional UX setup must not block startup
        logger.warning("Could not set bot command menu", exc_info=True)


async def _poll_loop(ctx: AppContext) -> None:
    """Long-poll Telegram with explicit conflict handling.

    aiogram's start_polling retries conflicts forever and floods logs. This loop
    returns control to the supervisor when another instance owns the token.
    """
    from aiogram.exceptions import TelegramConflictError

    assert ctx.bot is not None and ctx.dispatcher is not None
    bot = ctx.bot
    dispatcher = ctx.dispatcher
    settings = ctx.settings
    allowed = dispatcher.resolve_used_update_types()
    if settings.bot_drop_pending_updates:
        try:
            await bot.delete_webhook(drop_pending_updates=True)
        except Exception:  # noqa: BLE001 - best-effort cleanup
            logger.warning("Could not drop pending updates", exc_info=True)
    offset: int | None = None
    while True:
        try:
            updates = await bot.get_updates(
                offset=offset,
                timeout=30,
                allowed_updates=allowed,
            )
        except TelegramConflictError:
            ctx.polling_conflict = True
            logger.warning("New Telegram conflict; polling will pause and retry later")
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - network hiccup, keep polling
            logger.warning("getUpdates failed: %s", exc)
            await asyncio.sleep(3)
            continue
        for update in updates:
            offset = update.update_id + 1
            try:
                await dispatcher.feed_update(bot, update)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - one bad update must not kill the bot
                logger.exception("Failed to process update %s", update.update_id)


async def _polling_supervisor(ctx: AppContext) -> None:
    """Start polling only when no other bot instance owns getUpdates.

    Telegram allows only one consumer per bot token. A short preflight lets the
    web panel start even if an old copy or a VM keeps polling, and retries in the
    background until the token is free.
    """
    from aiogram.exceptions import TelegramConflictError

    assert ctx.bot is not None and ctx.dispatcher is not None
    while True:
        try:
            await ctx.bot.get_updates(limit=1, timeout=0)
        except TelegramConflictError:
            if not ctx.polling_conflict:
                logger.warning(
                    "Telegram polling conflict: another bot instance is using this token. "
                    "The panel will keep retrying every 30 seconds."
                )
            ctx.polling_conflict = True
            await asyncio.sleep(30)
            continue
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - network hiccup, keep retrying
            logger.warning("Polling preflight failed: %s", exc)
            await asyncio.sleep(10)
            continue

        ctx.polling_conflict = False
        ctx.polling_active = True
        logger.info("Bot polling started")
        try:
            await _poll_loop(ctx)
        finally:
            ctx.polling_active = False
        # If the loop ended because another instance took the token, retry.
        await asyncio.sleep(30)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(
            level=getattr(logging, settings.log_level.upper(), logging.INFO),
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        settings.ensure_dirs()
        db = Database(settings.resolved_database_url, echo=settings.db_echo)
        if settings.auto_create_tables:
            await db.create_all()
            from tgbot.db.migrate import stamp_head

            try:
                await asyncio.to_thread(stamp_head, settings)
            except Exception:  # noqa: BLE001 - dev convenience, never block startup
                logger.warning("Could not stamp Alembic head", exc_info=True)

        rag = RagService(settings)
        ai = AIService(settings, rag)
        userbot = UserbotManager(settings, db)
        ctx = AppContext(
            settings=settings,
            db=db,
            ai=ai,
            rag=rag,
            userbot=userbot,
        )
        ctx.bot = create_bot(settings)
        if ctx.bot is not None:
            ctx.dispatcher = create_dispatcher(ctx)

        app.state.ctx = ctx
        async with db.session() as session:
            await seed_globals(session, settings)
            await seed_all(session, settings)
            await userbot.start(session)

        from tgbot.services import jobs as jobs_service
        from tgbot.services import posts as posts_service

        async with db.session() as session:
            await jobs_service.recover_stuck_jobs(session)
            await posts_service.recover_stuck_posts(session)

        if settings.bot_enabled and ctx.bot is not None and ctx.dispatcher is not None:
            await _setup_bot_commands(ctx.bot)
            if settings.bot_mode == "webhook" and settings.web_public_url.startswith("https://"):
                secret = hashlib.sha256(settings.app_secret_key.encode()).hexdigest()[:48]
                await ctx.bot.set_webhook(
                    f"{settings.web_public_url.rstrip('/')}{settings.webhook_path}",
                    secret_token=secret,
                    allowed_updates=ctx.dispatcher.resolve_used_update_types(),
                )
                logger.info("Webhook configured")
            else:
                from tgbot.workers.loops import start_background_tasks

                ctx.polling_task = asyncio.create_task(_polling_supervisor(ctx))
                logger.info("Bot polling supervisor started")
        tasks = []
        if settings.run_scheduler:
            from tgbot.workers.loops import start_background_tasks

            tasks = start_background_tasks(ctx)

        try:
            yield
        finally:
            from tgbot.workers.loops import stop_background_tasks

            if tasks:
                await stop_background_tasks(tasks)
            if ctx.dispatcher is not None and ctx.polling_task is not None:
                ctx.polling_task.cancel()
                await asyncio.gather(ctx.polling_task, return_exceptions=True)
            if ctx.bot is not None:
                try:
                    await ctx.bot.session.close()
                except Exception:
                    pass
            await userbot.stop()
            await db.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs" if not settings.is_production else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if not settings.is_production else None,
    )
    app.state.ctx = None

    app.add_middleware(GZipMiddleware, minimum_size=1000)
    if not settings.is_production:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def db_session_middleware(request: Request, call_next):
        ctx: AppContext | None = request.app.state.ctx
        if ctx is None:
            return await call_next(request)
        async with ctx.db.session() as session:
            request.state.db = session
            response = await call_next(request)
            if response.status_code >= 500:
                await session.rollback()
            else:
                await session.commit()
            return response

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if settings.is_production and not request.url.path.startswith("/api/docs"):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval' https://telegram.org; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
                "connect-src 'self' https://telegram.org https://oauth.telegram.org; "
                "frame-src https://telegram.org https://oauth.telegram.org; "
                "frame-ancestors 'none'",
            )
        return response

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict:
        return {"ok": True, "service": settings.app_name}

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Внутренняя ошибка сервера"}, status_code=500)

    app.include_router(api_router)

    if ctx_secret := hashlib.sha256(settings.app_secret_key.encode()).hexdigest()[:48]:

        @app.post(settings.webhook_path, include_in_schema=False)
        async def telegram_webhook(request: Request):
            from aiogram.types import Update

            if request.headers.get("x-telegram-bot-api-secret-token") != ctx_secret:
                return JSONResponse({"ok": False}, status_code=403)
            ctx: AppContext | None = request.app.state.ctx
            if ctx is None or ctx.bot is None or ctx.dispatcher is None:
                return JSONResponse({"ok": False}, status_code=503)
            try:
                data = await request.json()
                update = Update.model_validate(data, context={"bot": ctx.bot})
                await ctx.dispatcher.feed_update(ctx.bot, update)
            except Exception:  # noqa: BLE001 - acknowledge to avoid Telegram retry storm
                logger.exception("Telegram webhook update failed")
            return {"ok": True}

    dist = Path(__file__).resolve().parents[2] / "web" / "dist"
    if dist.exists():
        assets = dist / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith(("api/", "tg/", "healthz")):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = dist / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        async def dev_index():
            return HTMLResponse(
                "<h1>TG Admin Bot</h1><p>Frontend не собран. Для разработки: "
                "<code>cd web && pnpm install && pnpm dev</code> (http://localhost:5173).</p>"
                "<p>API: <a href='/api/docs'>/api/docs</a></p>"
            )

    return app
