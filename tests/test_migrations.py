from __future__ import annotations

import asyncio
import shutil
import sqlite3
import uuid
from pathlib import Path

from tgbot.config import Settings
from tgbot.db.migrate import stamp_head
from tgbot.db.session import Database


def test_stamp_head_sets_alembic_revision():
    base = Path(".tmp") / f"migrate-{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=True)
    db_path = base / "test.db"
    settings = Settings(
        _env_file=None,
        data_dir=base,
        database_url=f"sqlite+aiosqlite:///{db_path.as_posix()}",
        rag_enabled=False,
    )
    try:
        db = Database(settings.resolved_database_url)
        asyncio.run(db.create_all())
        asyncio.run(db.dispose())
        stamp_head(settings)
        connection = sqlite3.connect(db_path)
        try:
            rows = connection.execute("select version_num from alembic_version").fetchall()
        finally:
            connection.close()
        assert rows == [("e3f4a5b6c7d8",)]
    finally:
        shutil.rmtree(base, ignore_errors=True)
