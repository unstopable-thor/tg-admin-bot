from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.base import utcnow
from tgbot.db.models import AppSetting, AuditLog, Chat, ChatMember, ChatSettings, User, WebUser
from tgbot.schemas.settings import (
    AIConfig,
    AntifloodConfig,
    CaptchaConfig,
    ChatSettingsPatch,
    GamificationConfig,
    InactivityConfig,
    LinkPolicyConfig,
    RestrictionsConfig,
    ServiceCleanupConfig,
    TaggingConfig,
)
from tgbot.utils.time import iso_utc

CONFIG_FIELDS: dict[str, Any] = {
    "service_cleanup": ServiceCleanupConfig,
    "restrictions": RestrictionsConfig,
    "captcha": CaptchaConfig,
    "antiflood": AntifloodConfig,
    "link_policy": LinkPolicyConfig,
    "inactivity": InactivityConfig,
    "tagging": TaggingConfig,
    "ai": AIConfig,
    "gamification": GamificationConfig,
}


def dt(value: datetime | None) -> str | None:
    return iso_utc(value)


async def upsert_user(session: AsyncSession, tg_user: Any) -> User:
    result = await session.execute(select(User).where(User.tg_id == int(tg_user.id)))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(
            tg_id=int(tg_user.id),
            username=getattr(tg_user, "username", None),
            first_name=getattr(tg_user, "first_name", None),
            last_name=getattr(tg_user, "last_name", None),
            language_code=getattr(tg_user, "language_code", None),
            is_bot=bool(getattr(tg_user, "is_bot", False)),
            is_premium=bool(getattr(tg_user, "is_premium", False)),
        )
        session.add(user)
        await session.flush()
        return user
    changed = False
    for attr in ("username", "first_name", "last_name", "language_code"):
        value = getattr(tg_user, attr, None)
        if value is not None and getattr(user, attr) != value:
            setattr(user, attr, value)
            changed = True
    is_premium = bool(getattr(tg_user, "is_premium", False))
    if user.is_premium != is_premium:
        user.is_premium = is_premium
        changed = True
    if changed:
        user.updated_at = utcnow()
    return user


async def upsert_chat(
    session: AsyncSession,
    tg_chat: Any,
    *,
    added_by: User | None = None,
) -> Chat:
    result = await session.execute(select(Chat).where(Chat.tg_id == int(tg_chat.id)))
    chat = result.scalar_one_or_none()
    if chat is None:
        chat = Chat(
            tg_id=int(tg_chat.id),
            type=str(getattr(tg_chat, "type", "supergroup")),
            title=getattr(tg_chat, "title", None) or getattr(tg_chat, "full_name", "") or "",
            username=getattr(tg_chat, "username", None),
            added_by_id=added_by.id if added_by else None,
        )
        session.add(chat)
        await session.flush()
    else:
        chat.type = str(getattr(tg_chat, "type", chat.type))
        chat.title = getattr(tg_chat, "title", None) or chat.title
        chat.username = getattr(tg_chat, "username", chat.username)
        chat.updated_at = utcnow()
    await get_chat_settings(session, chat.id)
    return chat


async def get_chat_by_tg_id(session: AsyncSession, tg_id: int) -> Chat | None:
    result = await session.execute(select(Chat).where(Chat.tg_id == int(tg_id)))
    return result.scalar_one_or_none()


async def get_chat_settings(session: AsyncSession, chat_id: int) -> ChatSettings:
    settings = await session.get(ChatSettings, chat_id)
    if settings is None:
        settings = ChatSettings(chat_id=chat_id)
        session.add(settings)
        await session.flush()
    return settings


async def get_member(session: AsyncSession, chat_id: int, user_id: int) -> ChatMember | None:
    result = await session.execute(
        select(ChatMember).where(ChatMember.chat_id == chat_id, ChatMember.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def ensure_member(
    session: AsyncSession,
    chat: Chat,
    user: User,
    *,
    status: str = "member",
    joined_at: datetime | None = None,
    invited_by: int | None = None,
) -> ChatMember:
    member = await get_member(session, chat.id, user.id)
    if member is None:
        member = ChatMember(
            chat_id=chat.id,
            user_id=user.id,
            status=status,
            joined_at=joined_at or utcnow(),
            is_bot=user.is_bot,
            invited_by=invited_by,
        )
        session.add(member)
        await session.flush()
    else:
        member.status = status
        if joined_at and not member.joined_at:
            member.joined_at = joined_at
        member.is_bot = user.is_bot
    return member


def merged_config(settings: ChatSettings, field: str) -> Any:
    model = CONFIG_FIELDS[field]
    current = getattr(settings, field) or {}
    return model.model_validate(current)


def serialize_settings(settings: ChatSettings) -> dict[str, Any]:
    data: dict[str, Any] = {
        "chat_id": settings.chat_id,
        "locale": settings.locale,
        "timezone": settings.timezone,
        "settings_version": settings.settings_version,
        "welcome_enabled": settings.welcome_enabled,
        "welcome_text": settings.welcome_text,
        "welcome_buttons": settings.welcome_buttons or [],
        "welcome_media_type": settings.welcome_media_type,
        "welcome_media_file_id": settings.welcome_media_file_id,
        "welcome_auto_delete_seconds": settings.welcome_auto_delete_seconds,
        "social_links": settings.social_links or [],
        "stopwords": settings.stopwords or [],
        "updated_at": dt(settings.updated_at),
    }
    for field in CONFIG_FIELDS:
        data[field] = merged_config(settings, field).model_dump(mode="json")
    return data


async def update_settings(
    session: AsyncSession,
    chat: Chat,
    patch: ChatSettingsPatch,
    *,
    actor_id: str | None = None,
    ip: str | None = None,
) -> ChatSettings:
    settings = await get_chat_settings(session, chat.id)
    data = patch.model_dump(exclude_unset=True, exclude_none=True)

    for field, model in CONFIG_FIELDS.items():
        if field not in data:
            continue
        current = getattr(settings, field) or {}
        incoming = data[field] or {}
        merged = {**current, **incoming}
        # Trigger sub-object is merged one level deeper.
        if field == "ai" and "triggers" in incoming:
            merged["triggers"] = {**(current.get("triggers") or {}), **(incoming.get("triggers") or {})}
        validated = model.model_validate(merged)
        setattr(settings, field, validated.model_dump(mode="json"))
        data.pop(field)

    if "social_links" in data:
        data["social_links"] = [
            link if isinstance(link, dict) else link.model_dump() for link in data["social_links"]
        ]
    if "welcome_buttons" in data:
        data["welcome_buttons"] = [
            button if isinstance(button, dict) else button.model_dump() for button in data["welcome_buttons"]
        ]

    for key, value in data.items():
        setattr(settings, key, value)
    settings.settings_version += 1
    settings.updated_at = utcnow()

    session.add(
        AuditLog(
            actor_type="web",
            actor_id=int(actor_id) if actor_id and actor_id.lstrip("-").isdigit() else None,
            action="chat.settings.update",
            entity_type="chat",
            entity_id=chat.id,
            chat_id=chat.id,
            payload={"fields": sorted(patch.model_dump(exclude_unset=True).keys())},
            ip=ip,
        )
    )
    await session.flush()
    return settings


async def write_audit(
    session: AsyncSession,
    *,
    action: str,
    actor_type: str = "system",
    actor_id: int | None = None,
    chat_id: int | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    payload: dict[str, Any] | None = None,
    ip: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        chat_id=chat_id,
        payload=payload or {},
        ip=ip,
    )
    session.add(entry)
    return entry


def web_user_public(user: WebUser) -> dict[str, Any]:
    return {
        "id": user.id,
        "tg_id": user.tg_id,
        "login": user.login,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "is_active": user.is_active,
        "has_password": bool(user.password_hash),
        "last_login_at": dt(user.last_login_at),
    }


async def get_app_setting(session: AsyncSession, key: str, default: Any = None) -> Any:
    row = await session.get(AppSetting, key)
    return row.value if row is not None else default


async def set_app_setting(session: AsyncSession, key: str, value: Any) -> AppSetting:
    row = await session.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=value)
        session.add(row)
    else:
        row.value = value
        row.updated_at = utcnow()
    await session.flush()
    return row
