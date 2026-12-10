from __future__ import annotations

from aiogram import Bot, Router
from aiogram.types import CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatSettings, User
from tgbot.services import captcha

router = Router(name="callbacks")


@router.callback_query(lambda query: bool(query.data and query.data.startswith("captcha:")))
async def on_captcha(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if chat is None or chat_settings is None or user is None or not callback.data:
        await callback.answer("Недоступно", show_alert=False)
        return
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer()
        return
    try:
        session_id = int(parts[1])
        index = int(parts[2])
    except ValueError:
        await callback.answer()
        return
    result = await captcha.handle_captcha_callback(bot, session, chat, chat_settings, user, session_id, index)
    if result.get("ok"):
        await callback.answer("Проверка пройдена ✅")
    elif result.get("reason") == "wrong":
        await callback.answer(f"Неверно. Осталось: {result.get('remaining', 0)}", show_alert=True)
    elif result.get("reason") == "failed":
        await callback.answer("Попытки исчерпаны", show_alert=True)
    elif result.get("reason") == "expired":
        await callback.answer("Время истекло", show_alert=True)
    else:
        await callback.answer("Уже обработано")
