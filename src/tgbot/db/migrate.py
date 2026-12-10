from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

from tgbot.config import Settings


def alembic_config(settings: Settings) -> Config:
    base = Path(__file__).resolve().parents[3]
    config = Config(str(base / "alembic.ini"))
    config.set_main_option("script_location", str(base / "migrations"))
    config.attributes["sqlalchemy_url"] = settings.resolved_database_url
    return config


def stamp_head(settings: Settings) -> None:
    """Mark a create_all-created development database as the current revision."""
    command.stamp(alembic_config(settings), "head")
