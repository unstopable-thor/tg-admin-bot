from __future__ import annotations

from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatMember, ChatSettings, User
from tgbot.services import moderation
from tgbot.services.common import get_app_setting, merged_config
from tgbot.services.permissions import is_chat_admin


async def _has_avatar(bot: Bot, tg_user_id: int) -> bool | None:
    try:
        photos = await bot.get_user_profile_photos(tg_user_id, limit=1)
        return bool(photos.total_count)
    except TelegramAPIError:
        return None


async def check_new_member(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    user: User,
    member: ChatMember,
) -> dict[str, Any]:
    cfg = merged_config(settings, "restrictions")
    if not cfg.enabled or user.is_bot:
        return {"ok": True, "issues": []}
    if cfg.exempt_whitelist and (member.is_whitelisted or member.is_trusted):
        return {"ok": True, "issues": []}
    if cfg.exempt_admins and await is_chat_admin(bot, chat.tg_id, user.tg_id):
        return {"ok": True, "issues": []}

    global_blacklist = await get_app_setting(session, "global_blacklist", []) or []
    if int(user.tg_id) in {int(value) for value in global_blacklist if str(value).lstrip("-").isdigit()}:
        await moderation.ban(
            bot,
            session,
            chat,
            user,
            member,
            reason="Глобальный бан-лист",
            source="blacklist",
        )
        return {"ok": False, "issues": ["global_blacklist"], "action": "ban"}

    issues: list[str] = []
    if cfg.require_username and not user.username:
        issues.append("no_username")
    if cfg.require_avatar:
        avatar = await _has_avatar(bot, user.tg_id)
        if avatar is False:
            issues.append("no_avatar")
    if cfg.min_account_score > 0 and int(user.tg_id) >= cfg.min_account_score:
        issues.append("account_too_new")

    if not issues:
        return {"ok": True, "issues": []}

    action = cfg.action
    if action == "warn":
        await moderation.warn(
            bot,
            session,
            chat,
            settings,
            user,
            member,
            reason="Не пройдены проверки нового участника: " + ", ".join(issues),
            source="restrictions",
        )
    elif action == "mute":
        await moderation.mute(
            bot,
            session,
            chat,
            user,
            member,
            minutes=cfg.mute_minutes,
            reason="Не пройдены проверки нового участника: " + ", ".join(issues),
            source="restrictions",
        )
    elif action == "kick":
        await moderation.kick(
            bot,
            session,
            chat,
            user,
            member,
            reason="Не пройдены проверки нового участника: " + ", ".join(issues),
            source="restrictions",
        )
    return {"ok": False, "issues": issues, "action": action}


def account_age_explanation() -> str:
    return (
        "Telegram не отдаёт дату регистрации аккаунта. Используется эвристика по "
        "диапазону Telegram ID и дате первого появления в чате."
    )
