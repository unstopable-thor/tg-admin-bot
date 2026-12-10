from __future__ import annotations

import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from pathlib import Path

from tgbot.config import Settings
from tgbot.services.backup import write_scheduled_backup


def test_scheduled_backup_contains_database_and_media(monkeypatch):
    base = Path(".tmp") / f"backup-{uuid.uuid4().hex}"
    (base / "media").mkdir(parents=True)
    db_path = base / "bot.db"
    connection = sqlite3.connect(db_path)
    connection.execute("create table sample (id integer primary key, name text)")
    connection.execute("insert into sample (name) values ('test')")
    connection.commit()
    connection.close()
    (base / "media" / "note.txt").write_text("media", encoding="utf-8")

    monkeypatch.setattr(tempfile, "tempdir", str((base / "tmp").resolve()))
    (base / "tmp").mkdir()
    settings = Settings(
        _env_file=None,
        data_dir=base,
        database_url=f"sqlite+aiosqlite:///{db_path.as_posix()}",
        rag_enabled=False,
    )
    try:
        path = write_scheduled_backup(settings, keep=3)
        assert path.exists()
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
        assert "bot.db" in names
        assert "media/note.txt" in names
    finally:
        shutil.rmtree(base, ignore_errors=True)
