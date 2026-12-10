from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

SUPPORTED_LOCALES = {"ru", "en"}


class SocialLink(BaseModel):
    model_config = ConfigDict(extra="ignore")

    platform: str = "website"
    label: str = "Сайт"
    url: str = "https://example.com"
    icon: str = "link"
    sort_order: int = 0
    enabled: bool = True
    clicks: int = 0

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("URL must start with http:// or https://")
        return value


class ButtonItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str = Field(min_length=1, max_length=64)
    url: str

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("URL must start with http:// or https://")
        return value


class ServiceCleanupConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    join: bool = True
    leave: bool = True
    title: bool = True
    photo: bool = True
    pinned: bool = True
    videochat: bool = True
    migration: bool = True
    bot_message_ttl: int = Field(default=0, ge=0, le=86400)


class RestrictionsConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    require_username: bool = False
    require_avatar: bool = False
    min_account_score: int = Field(default=0, ge=0, description="Heuristic minimum Telegram user id")
    min_days_in_chat: int = Field(default=0, ge=0, le=3650)
    action: Literal["warn", "mute", "kick"] = "warn"
    mute_minutes: int = Field(default=60, ge=1, le=525600)
    warn_limit: int = Field(default=3, ge=1, le=20)
    warn_action: Literal["mute", "kick"] = "mute"
    warn_mute_minutes: int = Field(default=60, ge=1, le=10080)
    exempt_admins: bool = True
    exempt_whitelist: bool = True


class CaptchaConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    timeout_seconds: int = Field(default=300, ge=30, le=3600)
    attempts: int = Field(default=3, ge=1, le=10)
    action: Literal["kick", "ban"] = "kick"
    mode: Literal["emoji", "math", "button"] = "emoji"
    restrict_on_join: bool = True


class AntifloodConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    window_seconds: int = Field(default=10, ge=2, le=300)
    max_messages: int = Field(default=7, ge=2, le=100)
    duplicate_count: int = Field(default=3, ge=2, le=20)
    duplicate_window_seconds: int = Field(default=300, ge=10, le=3600)
    max_mentions: int = Field(default=8, ge=1, le=50)
    mute_minutes: int = Field(default=10, ge=1, le=10080)
    delete: bool = True


class LinkPolicyConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    action: Literal["delete", "delete_warn", "delete_mute"] = "delete_warn"
    allow_domains: list[str] = Field(default_factory=list)
    block_invites: bool = True
    block_forwarded: bool = False
    bypass_ranks: list[int] = Field(default_factory=list)
    mute_minutes: int = Field(default=10, ge=1, le=10080)
    warn_text: str = ""


class InactivityConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    active_days: int = Field(default=7, ge=1, le=365)
    warn_after_days: int = Field(default=14, ge=2, le=3650)
    remove_after_days: int = Field(default=30, ge=3, le=3650)
    action: Literal["kick", "ban"] = "kick"
    dm: bool = True
    public_warning: bool = False
    exempt_admins: bool = True
    exempt_whitelist: bool = True
    exempt_ranks: list[int] = Field(default_factory=list)

    @field_validator("remove_after_days")
    @classmethod
    def _validate_order(cls, value: int, info) -> int:
        warn = info.data.get("warn_after_days")
        if warn and value <= warn:
            raise ValueError("remove_after_days must be greater than warn_after_days")
        return value


class TaggingConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    active_days: int = Field(default=7, ge=1, le=365)
    batch_size: int = Field(default=5, ge=1, le=50)
    delay_ms: int = Field(default=1500, ge=300, le=10000)
    max_messages: int = Field(default=20, ge=1, le=200)


class AITriggers(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mention: bool = True
    reply: bool = True
    command: bool = True
    name: str = Field(default="бот", max_length=64)
    keywords: list[str] = Field(default_factory=list)
    random_chance: int = Field(default=0, ge=0, le=100)
    private: bool = True


class AIConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    persona_id: int | None = None
    triggers: AITriggers = Field(default_factory=AITriggers)
    cooldown_seconds: int = Field(default=5, ge=0, le=3600)
    context_messages: int = Field(default=20, ge=0, le=100)
    max_tokens: int = Field(default=600, ge=50, le=4000)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    rag_enabled: bool = False
    vision_enabled: bool = False
    moderation_enabled: bool = False
    moderation_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    daily_token_cap: int = Field(default=100000, ge=0, le=100_000_000)
    auto_reply: bool = False
    model: str | None = None
    system_extra: str = ""
    proactive_enabled: bool = False
    proactive_frequency: Literal["1h", "10h", "30h", "1min"] = "1h"
    proactive_only_when_active: bool = True
    proactive_active_window_minutes: int = Field(default=30, ge=5, le=240)
    rudeness: int = Field(default=0, ge=0, le=5)


class GamificationConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    points_per_message: int = Field(default=1, ge=0, le=100)
    cooldown_seconds: int = Field(default=60, ge=0, le=3600)
    daily_cap: int = Field(default=100, ge=0, le=100000)
    rank_up_announce: bool = True
    reputation_enabled: bool = True
    rep_daily_limit: int = Field(default=5, ge=0, le=100)
    streak_bonus: bool = True
    shop_enabled: bool = True
    season_id: int | None = None


def _defaults(model: type[BaseModel]) -> dict[str, Any]:
    return model().model_dump(mode="json")


DEFAULT_SERVICE_CLEANUP = _defaults(ServiceCleanupConfig)
DEFAULT_RESTRICTIONS = _defaults(RestrictionsConfig)
DEFAULT_CAPTCHA = _defaults(CaptchaConfig)
DEFAULT_ANTIFLOOD = _defaults(AntifloodConfig)
DEFAULT_LINK_POLICY = _defaults(LinkPolicyConfig)
DEFAULT_INACTIVITY = _defaults(InactivityConfig)
DEFAULT_TAGGING = _defaults(TaggingConfig)
DEFAULT_AI = _defaults(AIConfig)
DEFAULT_GAMIFICATION = _defaults(GamificationConfig)


def validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone: {value}") from exc
    return value


def parse_model(model: type[BaseModel], data: dict[str, Any] | None) -> Any:
    return model.model_validate(data or {})


class ChatSettingsPatch(BaseModel):
    """Partial update accepted by the web API. Config subgroups are merged server-side."""

    model_config = ConfigDict(extra="ignore")

    locale: str | None = None
    timezone: str | None = None
    welcome_enabled: bool | None = None
    welcome_text: str | None = Field(default=None, max_length=4096)
    welcome_buttons: list[ButtonItem] | None = None
    welcome_media_type: str | None = None
    welcome_media_file_id: str | None = None
    welcome_auto_delete_seconds: int | None = Field(default=None, ge=0, le=86400)
    social_links: list[SocialLink] | None = None
    service_cleanup: dict[str, Any] | None = None
    restrictions: dict[str, Any] | None = None
    captcha: dict[str, Any] | None = None
    antiflood: dict[str, Any] | None = None
    stopwords: list[str] | None = None
    link_policy: dict[str, Any] | None = None
    inactivity: dict[str, Any] | None = None
    tagging: dict[str, Any] | None = None
    ai: dict[str, Any] | None = None
    gamification: dict[str, Any] | None = None

    @field_validator("locale")
    @classmethod
    def _validate_locale(cls, value: str | None) -> str | None:
        if value is not None and value not in SUPPORTED_LOCALES:
            raise ValueError("Unsupported locale")
        return value

    @field_validator("timezone")
    @classmethod
    def _validate_tz(cls, value: str | None) -> str | None:
        return validate_timezone(value) if value else value

    @field_validator("welcome_media_type")
    @classmethod
    def _validate_media(cls, value: str | None) -> str | None:
        if value is not None and value not in {"photo", "video", "animation"}:
            raise ValueError("Unsupported media type")
        return value
