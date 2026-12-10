from __future__ import annotations

import re

from aiogram import Bot, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.bot.helpers import resolve_target
from tgbot.config import Settings
from tgbot.db.models import Chat, ChatSettings, User
from tgbot.services import moderation
from tgbot.services.permissions import bot_chat_admin, can_moderate, target_is_protected
from tgbot.utils.mentions import user_mention
from tgbot.utils.time import format_duration, parse_duration

router = Router(name="moderation")


async def _guard(
    message: Message,
    bot: Bot,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None,
    *,
    need_delete: bool = False,
) -> bool:
    if user is None:
        return False
    if chat is None:
        await message.reply("Команда доступна только в группе.")
        return False
    if not await can_moderate(bot, app_settings, chat.tg_id, user.tg_id):
        await message.reply("Недостаточно прав.")
        return False
    is_admin, rights = await bot_chat_admin(bot, chat.tg_id)
    if not is_admin:
        await message.reply("Бот не администратор чата. Выдайте права и повторите.")
        return False
    if need_delete and not rights.get("delete_messages"):
        await message.reply("У бота нет права удалять сообщения.")
        return False
    if not need_delete and not rights.get("restrict_members"):
        await message.reply("У бота нет права ограничивать участников.")
        return False
    return True


async def _prepare_target(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat,
):
    target, member, rest = await resolve_target(bot, session, chat, message)
    if target is None or member is None:
        await message.reply("Ответьте на сообщение или укажите @username / ID.")
        return None, None, rest
    if await target_is_protected(bot, app_settings, session, chat.id, chat.tg_id, target.tg_id):
        await message.reply("Этот участник защищён от действий.")
        return None, None, rest
    return target, member, rest


@router.message(Command("warn"))
async def cmd_warn(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if not await _guard(message, bot, app_settings, chat, user):
        return
    if chat is None or chat_settings is None:
        return
    target, member, reason = await _prepare_target(message, bot, session, app_settings, chat)
    if target is None or member is None:
        return
    result = await moderation.warn(
        bot,
        session,
        chat,
        chat_settings,
        target,
        member,
        reason=reason,
        actor=user,
        source="manual",
        message_id=message.message_id,
    )
    text = f"⚠️ {user_mention(target)} предупреждён ({result['warnings']}/{result['limit']})."
    if result.get("escalation"):
        text += "\nПрименена автоматическая мера."
    await message.reply(text)


@router.message(Command("mute"))
async def cmd_mute(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None = None,
) -> None:
    if not await _guard(message, bot, app_settings, chat, user):
        return
    if chat is None:
        return
    target, member, rest = await _prepare_target(message, bot, session, app_settings, chat)
    if target is None or member is None:
        return
    duration = None
    reason = rest
    if rest:
        first, _, tail = rest.partition(" ")
        parsed = parse_duration(first)
        if parsed is not None:
            duration = parsed
            reason = tail.strip()
    minutes = int(duration.total_seconds() // 60) if duration else 60
    result = await moderation.mute(
        bot,
        session,
        chat,
        target,
        member,
        minutes=minutes,
        reason=reason,
        actor=user,
        message_id=message.message_id,
    )
    if result["ok"]:
        await message.reply(f"🔇 {user_mention(target)} в муте на {format_duration(minutes * 60)}.")
    else:
        await message.reply("Не удалось выдать мут. Проверьте права бота.")


@router.message(Command("unmute"))
async def cmd_unmute(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None = None,
) -> None:
    if not await _guard(message, bot, app_settings, chat, user):
        return
    if chat is None:
        return
    target, member, reason = await _prepare_target(message, bot, session, app_settings, chat)
    if target is None or member is None:
        return
    result = await moderation.unmute(
        bot,
        session,
        chat,
        target,
        member,
        reason=reason,
        actor=user,
        message_id=message.message_id,
    )
    await message.reply("🔊 Мут снят." if result["ok"] else "Не удалось снять мут.")


@router.message(Command("ban"))
async def cmd_ban(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None = None,
) -> None:
    if not await _guard(message, bot, app_settings, chat, user):
        return
    if chat is None:
        return
    target, member, reason = await _prepare_target(message, bot, session, app_settings, chat)
    if target is None or member is None:
        return
    duration = None
    reason_text = reason
    if reason:
        first, _, tail = reason.partition(" ")
        parsed = parse_duration(first)
        if parsed is not None:
            duration = parsed
            reason_text = tail.strip()
    minutes = int(duration.total_seconds() // 60) if duration else None
    result = await moderation.ban(
        bot,
        session,
        chat,
        target,
        member,
        reason=reason_text,
        actor=user,
        message_id=message.message_id,
        revoke=True,
        minutes=minutes,
    )
    if result["ok"]:
        suffix = f" на {format_duration(minutes * 60)}" if minutes else " навсегда"
        await message.reply(f"🚫 {user_mention(target)} забанен{suffix}.")
    else:
        await message.reply("Не удалось забанить.")


@router.message(Command("unban"))
async def cmd_unban(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None = None,
) -> None:
    if not await _guard(message, bot, app_settings, chat, user):
        return
    if chat is None:
        return
    target, member, reason = await resolve_target(bot, session, chat, message)
    if target is None:
        return
    result = await moderation.unban(
        bot,
        session,
        chat,
        target,
        member,
        reason=reason,
        actor=user,
        message_id=message.message_id,
    )
    await message.reply("✅ Разбанен." if result["ok"] else "Не удалось разбанить.")


@router.message(Command("kick"))
async def cmd_kick(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None = None,
) -> None:
    if not await _guard(message, bot, app_settings, chat, user):
        return
    if chat is None:
        return
    target, member, reason = await _prepare_target(message, bot, session, app_settings, chat)
    if target is None or member is None:
        return
    result = await moderation.kick(
        bot,
        session,
        chat,
        target,
        member,
        reason=reason,
        actor=user,
        message_id=message.message_id,
    )
    await message.reply("👢 Исключён." if result["ok"] else "Не удалось исключить.")


@router.message(Command("del"))
async def cmd_delete(
    message: Message,
    bot: Bot,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None = None,
) -> None:
    if not await _guard(message, bot, app_settings, chat, user, need_delete=True):
        return
    if chat is None:
        return
    if not message.reply_to_message:
        await message.reply("Ответьте на сообщение, которое нужно удалить.")
        return
    ok = await moderation.delete_message_safe(bot, chat.tg_id, message.reply_to_message.message_id)
    await message.reply("🗑 Удалено." if ok else "Не удалось удалить.")


_TEXT_COMMAND_RE = re.compile(
    r"^(?:(?:@\w+|бот)[,:]?\s+)?"
    r"(мут|замут|замутить|мьют|размут|анмут|бан|забанить|разбан|разбанить|"
    r"кик|кикнуть|варн|пред|предупреждение|удалить|дел)"
    r"(?=\s|$)(?:\s+(.*))?$",
    re.IGNORECASE | re.DOTALL,
)

_TEXT_ACTIONS = {
    "мут": "mute",
    "замут": "mute",
    "замутить": "mute",
    "мьют": "mute",
    "размут": "unmute",
    "анмут": "unmute",
    "бан": "ban",
    "забанить": "ban",
    "разбан": "unban",
    "разбанить": "unban",
    "кик": "kick",
    "кикнуть": "kick",
    "варн": "warn",
    "пред": "warn",
    "предупреждение": "warn",
    "удалить": "delete",
    "дел": "delete",
}


class TextModerationFilter(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        return bool(message.text and _TEXT_COMMAND_RE.match(message.text.strip()))


@router.message(TextModerationFilter())
async def on_text_moderation(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
    is_admin: bool = False,
) -> None:
    """Russian text moderation commands for chat admins and the owner."""
    if not is_admin or user is None or chat is None or not message.text:
        return
    match = _TEXT_COMMAND_RE.match(message.text.strip())
    if match is None:
        return
    command = match.group(1).lower()
    rest = (match.group(2) or "").strip()
    action = _TEXT_ACTIONS.get(command)
    if action is None:
        return
    normalized = f"{command} {rest}".strip()
    if normalized != message.text:
        message = message.model_copy(update={"text": normalized, "caption": None, "entities": []})
    if action == "warn":
        if chat_settings is None:
            return
        await cmd_warn(message, bot, session, app_settings, chat, chat_settings, user)
    elif action == "delete":
        await cmd_delete(message, bot, app_settings, chat, user)
    else:
        handler = {
            "mute": cmd_mute,
            "unmute": cmd_unmute,
            "ban": cmd_ban,
            "unban": cmd_unban,
            "kick": cmd_kick,
        }[action]
        await handler(message, bot, session, app_settings, chat, user)
