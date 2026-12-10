from __future__ import annotations

from typing import Any

from aiogram.types import Chat, Message


def chat_is_group(chat: Chat | None) -> bool:
    return bool(chat and chat.type in {"group", "supergroup"})


def chat_is_channel(chat: Chat | None) -> bool:
    return bool(chat and chat.type == "channel")


def message_text(message: Message) -> str:
    return message.text or message.caption or ""


def message_entities(message: Message) -> list[Any]:
    return list(message.entities or message.caption_entities or [])


def extract_target_user_id(message: Message) -> tuple[int | None, str | None]:
    """Return (telegram_id, username) of the moderation target."""
    if message.reply_to_message and message.reply_to_message.from_user:
        user = message.reply_to_message.from_user
        return user.id, user.username
    for entity in message_entities(message):
        if getattr(entity, "type", "") == "text_mention" and getattr(entity, "user", None):
            return int(entity.user.id), entity.user.username
    text = message_text(message)
    for token in (text or "").split()[1:]:
        token = token.strip()
        if token.startswith("@"):
            return None, token[1:]
        if token.lstrip("-").isdigit():
            return int(token), None
    return None, None


def strip_target_from_args(text: str) -> str:
    parts = (text or "").split(maxsplit=2)
    if len(parts) < 2:
        return ""
    # command + [target] + reason
    rest = parts[2] if len(parts) > 2 else ""
    return rest.strip()


def format_user_ref(tg_id: int | None, username: str | None, name: str | None = None) -> str:
    if username:
        return f"@{username}"
    if tg_id:
        return name or f"id{tg_id}"
    return "пользователь"


def media_payload(message: Message) -> dict[str, Any]:
    if message.photo:
        photo = message.photo[-1]
        return {"type": "photo", "file_id": photo.file_id, "file_unique_id": photo.file_unique_id}
    if message.video:
        return {
            "type": "video",
            "file_id": message.video.file_id,
            "file_unique_id": message.video.file_unique_id,
        }
    if message.animation:
        return {
            "type": "animation",
            "file_id": message.animation.file_id,
            "file_unique_id": message.animation.file_unique_id,
        }
    if message.document:
        return {
            "type": "document",
            "file_id": message.document.file_id,
            "file_unique_id": message.document.file_unique_id,
            "file_name": message.document.file_name,
            "mime_type": message.document.mime_type,
            "file_size": message.document.file_size,
        }
    if message.sticker:
        return {"type": "sticker", "file_id": message.sticker.file_id, "emoji": message.sticker.emoji}
    return {}
