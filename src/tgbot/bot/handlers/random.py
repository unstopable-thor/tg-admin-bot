from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.bot.helpers import command_args
from tgbot.db.models import Chat, ChatSettings, User
from tgbot.services import randomizer

router = Router(name="random")


@router.message(Command("random"))
async def cmd_random(
    message: Message,
    session: AsyncSession,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if chat is None or chat_settings is None or user is None:
        await message.reply("Команда доступна только в группе.")
        return
    parts = command_args(message).split()
    count = 1
    audience = "active"
    if parts and parts[0].isdigit():
        count = max(1, min(int(parts[0]), 10))
        parts = parts[1:]
    if parts:
        mapping = {
            "all": "all",
            "все": "all",
            "active": "active",
            "активные": "active",
            "inactive": "inactive",
            "selected": "selected",
            "выбранные": "selected",
        }
        audience = mapping.get(parts[0].lower(), audience)
    result = await randomizer.draw_winners(
        session,
        chat,
        chat_settings,
        audience=audience,  # type: ignore[arg-type]
        count=count,
        actor_id=user.id,
    )
    if not result["ok"]:
        await message.reply("Нет подходящих участников.")
        return
    await message.reply(randomizer.format_winners_text(result["winners"]))


@router.message(Command("roll"))
async def cmd_roll(message: Message) -> None:
    await message.answer_dice(emoji="🎲")
