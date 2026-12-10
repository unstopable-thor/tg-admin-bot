from __future__ import annotations

from typing import Any

from aiogram import Bot
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatMember, ChatSettings, User
from tgbot.services import moderation
from tgbot.services.common import merged_config
from tgbot.services.permissions import member_rank_permission
from tgbot.utils.links import find_violations
from tgbot.utils.telegram import message_entities, message_text
from tgbot.utils.text import contains_stopword


async def enforce_links(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    user: User,
    member: ChatMember,
    message: Message,
    *,
    is_admin: bool = False,
) -> dict[str, Any]:
    cfg = merged_config(settings, "link_policy")
    if not cfg.enabled or is_admin or member.is_whitelisted or member.is_trusted:
        return {"ok": True, "violations": []}
    if await member_rank_permission(session, chat.id, user.id, "bypass_links"):
        return {"ok": True, "violations": []}
    if getattr(message, "forward_origin", None) is not None and not cfg.block_forwarded:
        return {"ok": True, "violations": []}

    text = message_text(message)
    violations = find_violations(
        text,
        message_entities(message),
        allow_domains=cfg.allow_domains,
        block_invites=cfg.block_invites,
    )
    if not violations:
        return {"ok": True, "violations": []}

    if cfg.action in {"delete", "delete_warn", "delete_mute"}:
        await moderation.delete_message_safe(bot, chat.tg_id, message.message_id)

    warning = cfg.warn_text or "Ссылки в этом чате запрещены."
    if cfg.action == "delete_warn":
        await moderation.warn(
            bot,
            session,
            chat,
            settings,
            user,
            member,
            reason=warning,
            source="links",
            message_id=message.message_id,
        )
    elif cfg.action == "delete_mute":
        await moderation.mute(
            bot,
            session,
            chat,
            user,
            member,
            minutes=cfg.mute_minutes,
            reason=warning,
            source="links",
            message_id=message.message_id,
        )
    await moderation.record_action(
        session,
        chat,
        action="delete_link",
        target=user,
        reason_code="link",
        reason_text=", ".join(info.domain for info in violations),
        source="links",
        telegram_message_id=message.message_id,
        meta={"urls": [info.url for info in violations]},
    )
    return {"ok": False, "violations": violations}


async def enforce_stopwords(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    user: User,
    member: ChatMember,
    message: Message,
    *,
    is_admin: bool = False,
) -> dict[str, Any]:
    if is_admin or member.is_whitelisted or member.is_trusted:
        return {"ok": True, "matched": None}
    text = message_text(message)
    matched = contains_stopword(text, settings.stopwords or [])
    if not matched:
        return {"ok": True, "matched": None}
    await moderation.delete_message_safe(bot, chat.tg_id, message.message_id)
    await moderation.warn(
        bot,
        session,
        chat,
        settings,
        user,
        member,
        reason=f"Запрещённое выражение: {matched}",
        source="stopword",
        message_id=message.message_id,
    )
    await moderation.record_action(
        session,
        chat,
        action="delete_stopword",
        target=user,
        reason_code="stopword",
        reason_text=matched[:255],
        source="stopword",
        telegram_message_id=message.message_id,
    )
    return {"ok": False, "matched": matched}
