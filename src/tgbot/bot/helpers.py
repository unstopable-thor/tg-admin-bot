from __future__ import annotations

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatMember, User
from tgbot.services.common import ensure_member, get_member, upsert_user
from tgbot.utils.telegram import extract_target_user_id, message_text


def command_args(message: Message) -> str:
    text = message_text(message)
    parts = text.split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


async def resolve_target(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    message: Message,
) -> tuple[User | None, ChatMember | None, str]:
    """Resolve target user and return (user, member, remainder text)."""
    args = command_args(message)

    if message.reply_to_message and message.reply_to_message.from_user:
        reply_user = message.reply_to_message.from_user
        user = await upsert_user(session, reply_user)
        member = await get_member(session, chat.id, user.id)
        if member is None:
            member = await ensure_member(session, chat, user)
        return user, member, args

    tg_id, username = extract_target_user_id(message)
    remainder = args
    if tg_id is None and username:
        remainder = " ".join(args.split()[1:]).strip()
        try:
            target_chat = await bot.get_chat(f"@{username}")
            user = await upsert_user(session, target_chat)
        except TelegramAPIError:
            return None, None, remainder
    elif tg_id is not None:
        remainder = " ".join(args.split()[1:]).strip()
        try:
            target_chat = await bot.get_chat(tg_id)
            user = await upsert_user(session, target_chat)
        except TelegramAPIError:
            user = User(tg_id=int(tg_id), first_name=f"id{tg_id}")
            session.add(user)
            await session.flush()
    else:
        return None, None, args

    member = await get_member(session, chat.id, user.id)
    if member is None:
        member = await ensure_member(session, chat, user)
    return user, member, remainder
