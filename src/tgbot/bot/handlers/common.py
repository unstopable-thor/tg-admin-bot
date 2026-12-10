from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from tgbot.bot.i18n import normalize_locale, t
from tgbot.config import Settings
from tgbot.db.models import Chat, User
from tgbot.services.permissions import can_moderate

router = Router(name="common")


def panel_keyboard(url: str, label: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, url=url)]])


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    user: User,
    app_settings: Settings,
    chat: Chat | None,
    is_admin: bool,
) -> None:
    locale = normalize_locale(user.language_code)
    if message.chat.type != "private":
        await message.reply(t("help", locale))
        return
    is_owner = app_settings.is_owner(user.tg_id)
    if is_owner or is_admin:
        text = t(
            "start_admin",
            locale,
            name=user.first_name or user.display_name,
            url=app_settings.web_public_url,
        )
    else:
        text = t("start", locale, name=user.first_name or user.display_name)
    keyboard = panel_keyboard(app_settings.web_public_url, t("open_panel", locale))
    await message.answer(text, reply_markup=keyboard)


@router.message(Command("help"))
async def cmd_help(message: Message, user: User) -> None:
    await message.answer(t("help", normalize_locale(user.language_code)))


@router.message(Command("id"))
async def cmd_id(message: Message, user: User, chat: Chat | None) -> None:
    lines = [f"👤 Ваш ID: <code>{user.tg_id}</code>"]
    if chat:
        lines.append(f"💬 ID чата: <code>{chat.tg_id}</code>")
    if message.reply_to_message and message.reply_to_message.from_user:
        lines.append(f"↩️ ID пользователя: <code>{message.reply_to_message.from_user.id}</code>")
    await message.reply("\n".join(lines))


@router.message(Command("ping"))
async def cmd_ping(message: Message) -> None:
    await message.reply("🏓 Pong")


@router.message(Command("settings"))
async def cmd_settings(
    message: Message,
    user: User,
    bot,
    app_settings: Settings,
    chat: Chat | None,
) -> None:
    if chat is None:
        await message.answer(f"🖥 Панель управления: {app_settings.web_public_url}")
        return
    if not await can_moderate(bot, app_settings, chat.tg_id, user.tg_id):
        await message.reply(t("no_access", normalize_locale(user.language_code)))
        return
    url = f"{app_settings.web_public_url.rstrip('/')}/chats/{chat.id}"
    await message.answer(
        f"⚙️ {t('settings', normalize_locale(user.language_code))}",
        reply_markup=panel_keyboard(url, t("open_panel", normalize_locale(user.language_code))),
    )
