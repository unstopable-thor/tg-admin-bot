from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatSettings
from tgbot.services.common import merged_config

logger = logging.getLogger(__name__)

SERVICE_FLAGS = {
    "new_chat_members": "join",
    "left_chat_member": "leave",
    "new_chat_title": "title",
    "new_chat_photo": "photo",
    "delete_chat_photo": "photo",
    "pinned_message": "pinned",
    "video_chat_started": "videochat",
    "video_chat_ended": "videochat",
    "video_chat_scheduled": "videochat",
    "video_chat_participants_invited": "videochat",
    "migrate_to_chat_id": "migration",
    "migrate_from_chat_id": "migration",
    "forum_topic_created": "title",
    "forum_topic_edited": "title",
    "forum_topic_closed": "title",
    "forum_topic_reopened": "title",
    "general_forum_topic_hidden": "title",
    "general_forum_topic_unhidden": "title",
}


def service_kind(message: Message) -> str | None:
    content_type = getattr(message, "content_type", None)
    if content_type is None:
        return None
    value = getattr(content_type, "value", str(content_type))
    return SERVICE_FLAGS.get(value)


async def cleanup_service_message(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    message: Message,
) -> bool:
    cfg = merged_config(settings, "service_cleanup")
    if not cfg.enabled:
        return False
    kind = service_kind(message)
    if kind is None or not getattr(cfg, kind, False):
        return False
    try:
        await bot.delete_message(chat.tg_id, message.message_id)
        logger.info(
            "Deleted service message %s in chat %s (%s)",
            message.message_id,
            chat.tg_id,
            kind,
        )
        return True
    except TelegramAPIError as exc:
        logger.warning(
            "Failed to delete service message %s in chat %s (%s): %s",
            message.message_id,
            chat.tg_id,
            kind,
            exc,
        )
        return False
