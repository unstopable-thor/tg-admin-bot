from __future__ import annotations

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.bot.helpers import command_args
from tgbot.config import Settings
from tgbot.db.models import Chat, ChatSettings, User
from tgbot.services import tagging
from tgbot.services.jobs import create_job
from tgbot.services.permissions import can_tag
from tgbot.utils.text import escape_html

router = Router(name="tagging")

ALIASES = {
    "all": "all",
    "все": "all",
    "active": "active",
    "активные": "active",
    "inactive": "inactive",
    "неактивные": "inactive",
    "selected": "selected",
    "выбранные": "selected",
}


async def _run_tag(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None,
    audience: str,
    text: str,
) -> None:
    if chat is None or chat_settings is None or user is None:
        await message.reply("Команда доступна только в группе.")
        return
    if not await can_tag(bot, app_settings, session, chat.id, chat.tg_id, user):
        await message.reply("Недостаточно прав для тегалки.")
        return
    members = await tagging.audience_members(session, chat.id, audience, chat_settings)  # type: ignore[arg-type]
    if not members:
        await message.reply("Нет участников в выбранной аудитории.")
        return
    job = await create_job(
        session,
        job_type="tag_broadcast",
        chat_id=chat.id,
        created_by_id=user.id,
        payload={
            "audience": audience,
            "text": text,
            "user_ids": [member.user_id for member, _ in members] if audience == "selected" else [],
        },
    )
    await message.reply(
        f"📣 Запущено: {len(members)} участников, аудитория «{audience}».\n"
        f"Задача #{job.id}. Прогресс — в веб-панели."
    )


@router.message(Command("tag"))
async def cmd_tag(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    args = command_args(message)
    parts = args.split(maxsplit=1)
    audience_raw = parts[0].lower() if parts else "all"
    audience = ALIASES.get(audience_raw, None)
    if audience is None:
        await message.reply("Аудитория: all, active, inactive, selected.\nПример: /tag active Привет!")
        return
    text = parts[1].strip() if len(parts) > 1 else ""
    await _run_tag(message, bot, session, app_settings, chat, chat_settings, user, audience, text)


@router.message(Command("all"))
async def cmd_all(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    await _run_tag(
        message, bot, session, app_settings, chat, chat_settings, user, "all", command_args(message)
    )


@router.message(Command("active"))
async def cmd_active(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    await _run_tag(
        message, bot, session, app_settings, chat, chat_settings, user, "active", command_args(message)
    )


@router.message(Command("inactive"))
async def cmd_inactive(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    await _run_tag(
        message, bot, session, app_settings, chat, chat_settings, user, "inactive", command_args(message)
    )


@router.message(Command("selected"))
async def cmd_selected(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if chat is None:
        return
    if not command_args(message):
        users = await tagging.list_selection(session, chat.id)
        if not users:
            await message.reply("Список выбранных пуст. Отметьте участников через /select.")
            return
        names = ", ".join(escape_html(user.display_name) for user in users[:50])
        await message.reply(f"Выбрано ({len(users)}): {names}")
        return
    await _run_tag(
        message, bot, session, app_settings, chat, chat_settings, user, "selected", command_args(message)
    )


@router.message(Command("select"))
async def cmd_select(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if chat is None or chat_settings is None or user is None:
        await message.reply("Команда доступна только в группе.")
        return
    if not await can_tag(bot, app_settings, session, chat.id, chat.tg_id, user):
        await message.reply("Недостаточно прав.")
        return
    target = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target = message.reply_to_message.from_user
    if target is None:
        await message.reply("Ответьте на сообщение участника.")
        return
    from tgbot.services.common import upsert_user
    from tgbot.services.permissions import get_member_by_tg

    target_user = await upsert_user(session, target)
    member = await get_member_by_tg(session, chat.id, target_user.tg_id)
    if member is None:
        await message.reply("Участник не найден в базе чата.")
        return
    selected = await tagging.toggle_selection(session, chat.id, target_user.id, selected_by_user_id=user.id)
    await message.reply(
        f"{'✅ Добавлен в выбранные' if selected else '➖ Убран из выбранных'}: {escape_html(target_user.display_name)}"
    )


@router.message(Command("select_clear"))
async def cmd_select_clear(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    app_settings: Settings,
    chat: Chat | None,
    user: User | None = None,
) -> None:
    if chat is None or user is None:
        return
    if not await can_tag(bot, app_settings, session, chat.id, chat.tg_id, user):
        await message.reply("Недостаточно прав.")
        return
    await tagging.clear_selection(session, chat.id)
    await message.reply("🧹 Список выбранных очищен.")


@router.message(Command("tagstats"))
async def cmd_tagstats(message: Message, session: AsyncSession, chat: Chat | None) -> None:
    if chat is None:
        return
    stats = await tagging.tag_stats(session, chat.id)
    await message.reply(f"👥 Всего: {stats['total']}\n✅ Выбрано: {stats['selected']}")
