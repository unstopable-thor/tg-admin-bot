from __future__ import annotations

import io
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from tgbot.config import Settings


def create_backup_bytes(settings: Settings) -> bytes:
    """Create a zip with a consistent SQLite snapshot and media directory."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        db_url = settings.resolved_database_url
        if db_url.startswith("sqlite"):
            db_path = db_url.split("///", 1)[-1]
            source = Path(db_path)
            if source.exists():
                with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
                    temp_path = Path(tmp.name)
                try:
                    src = sqlite3.connect(str(source))
                    dst = sqlite3.connect(str(temp_path))
                    try:
                        src.backup(dst)
                    finally:
                        dst.close()
                        src.close()
                    archive.write(temp_path, arcname="bot.db")
                finally:
                    temp_path.unlink(missing_ok=True)
        media = settings.media_dir
        if media.exists():
            for path in media.rglob("*"):
                if path.is_file():
                    archive.write(path, arcname=f"media/{path.relative_to(media)}")
        archive.writestr(
            "README.txt",
            "TG Admin Bot backup. Restore: stop the app, replace data/bot.db and data/media, start the app.",
        )
    return buffer.getvalue()


def write_scheduled_backup(settings: Settings, *, keep: int = 7) -> Path:
    """Write a daily backup to data/backups and keep the most recent N archives."""
    directory = settings.data_dir / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    from tgbot.db.base import utcnow

    path = directory / f"backup-{utcnow():%Y%m%d-%H%M%S}.zip"
    path.write_bytes(create_backup_bytes(settings))
    archives = sorted(directory.glob("backup-*.zip"), key=lambda item: item.stat().st_mtime)
    for old in archives[:-keep] if keep > 0 else []:
        old.unlink(missing_ok=True)
    return path
