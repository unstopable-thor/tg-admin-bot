from __future__ import annotations

import shutil
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.session import Database


@pytest.fixture(autouse=True)
def clear_login_rate_limit() -> None:
    from tgbot.web import auth

    auth._login_attempts.clear()


@pytest.fixture
def settings() -> Settings:
    base = Path(".tmp") / f"test-{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield Settings(
            _env_file=None,
            data_dir=base,
            bot_token="",
            run_bot=False,
            run_scheduler=False,
            admin_password="test-password",
            app_secret_key="test-secret",
            rag_enabled=False,
            database_url="sqlite+aiosqlite:///:memory:",
        )
    finally:
        shutil.rmtree(base, ignore_errors=True)


@pytest_asyncio.fixture
async def database(settings: Settings) -> AsyncIterator[Database]:
    db = Database(settings.resolved_database_url)
    await db.create_all()
    try:
        yield db
    finally:
        await db.dispose()


@pytest_asyncio.fixture
async def session(database: Database) -> AsyncIterator[AsyncSession]:
    async with database.session_factory() as db_session:
        try:
            yield db_session
            await db_session.commit()
        except Exception:
            await db_session.rollback()
            raise
