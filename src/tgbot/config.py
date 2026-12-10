from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- General ---------------------------------------------------------
    app_name: str = "TG Admin Bot"
    env: str = "dev"
    log_level: str = "INFO"
    data_dir: Path = Path("data")

    # --- Telegram bot ----------------------------------------------------
    bot_token: str = ""
    bot_username: str = ""
    owner_telegram_ids: str = ""
    bot_mode: str = "polling"  # polling | webhook
    webhook_path: str = "/tg/webhook"
    run_bot: bool = True
    run_scheduler: bool = True
    bot_drop_pending_updates: bool = False

    # --- Web -------------------------------------------------------------
    web_public_url: str = "http://127.0.0.1:8000"
    app_secret_key: str = "dev-secret-change-me"
    admin_password: str = ""
    admin_password_hash: str = ""
    session_ttl_days: int = 7
    session_absolute_days: int = 30
    login_rate_limit_per_minute: int = 10
    cookie_secure: bool | None = None
    default_locale: str = "ru"
    default_timezone: str = "Europe/Moscow"

    # --- Database --------------------------------------------------------
    database_url: str = ""
    db_echo: bool = False
    auto_create_tables: bool = True

    # --- AI --------------------------------------------------------------
    ai_enabled: bool = True
    ai_base_url: str = "https://api.deepseek.com"
    ai_api_key: str = ""
    ai_model: str = "deepseek-flash"
    ai_reasoning_model: str = "deepseek-v4-pro"
    ai_vision_model: str = ""
    ai_timeout_seconds: int = 60
    ai_daily_token_cap: int = 100000
    ai_max_concurrency: int = 4

    # --- RAG -------------------------------------------------------------
    rag_enabled: bool = True
    qdrant_path: Path | None = None
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_cache_dir: Path | None = None
    rag_top_k: int = 5

    # --- Userbot ---------------------------------------------------------
    userbot_enabled: bool = False
    telegram_api_id: int | None = None
    telegram_api_hash: str = ""
    telegram_phone: str = ""
    userbot_session_key: str = ""

    # --- Limits ----------------------------------------------------------
    tag_batch_size: int = 5
    tag_delay_ms: int = 1500
    invite_daily_limit: int = 40
    invite_delay_seconds: int = 30
    max_upload_mb: int = 50
    messages_retention_days: int = 30
    backup_keep: int = 7
    traffic_provider: str = "yandex"
    yandex_traffic_key: str = ""
    digest_catch_up_minutes: int = 120

    # --- Integrations / ops ---------------------------------------------
    sentry_dsn: str = ""
    metrics_token: str = ""
    telegram_login_enabled: bool = True

    @field_validator("bot_mode")
    @classmethod
    def _validate_bot_mode(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"polling", "webhook"}:
            raise ValueError("bot_mode must be 'polling' or 'webhook'")
        return value

    @field_validator("telegram_api_id", mode="before")
    @classmethod
    def _empty_int(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value

    @property
    def owners(self) -> list[int]:
        result: list[int] = []
        for chunk in self.owner_telegram_ids.replace(";", ",").split(","):
            chunk = chunk.strip()
            if chunk.lstrip("-").isdigit():
                result.append(int(chunk))
        return result

    @property
    def is_production(self) -> bool:
        return self.env.lower() in {"prod", "production"}

    @property
    def bot_enabled(self) -> bool:
        return bool(self.bot_token and self.run_bot)

    @property
    def ai_available(self) -> bool:
        return bool(self.ai_enabled and self.ai_api_key)

    @property
    def userbot_configured(self) -> bool:
        return bool(self.userbot_enabled and self.telegram_api_id and self.telegram_api_hash)

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def qdrant_local_path(self) -> Path:
        return self.qdrant_path or (self.data_dir / "qdrant")

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.web_public_url.startswith("https://")

    @property
    def csrf_cookie_name(self) -> str:
        return "tgab_csrf"

    @property
    def session_cookie_name(self) -> str:
        return "tgab_session"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{(self.data_dir / 'bot.db').as_posix()}"

    @property
    def encryption_key(self) -> bytes:
        material = self.userbot_session_key or self.app_secret_key
        return hashlib.sha256(material.encode("utf-8")).digest()

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        if self.qdrant_url == "":
            self.qdrant_local_path.mkdir(parents=True, exist_ok=True)

    def is_owner(self, telegram_id: int | None) -> bool:
        return telegram_id is not None and telegram_id in self.owners


@lru_cache
def get_settings() -> Settings:
    return Settings()
