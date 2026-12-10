from __future__ import annotations

import secrets
from datetime import timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import CaptchaSession, Chat, ChatMember, ChatSettings, User
from tgbot.services import moderation
from tgbot.services.common import merged_config
from tgbot.utils.mentions import mention_html
from tgbot.utils.time import format_duration, now_utc

EMOJI_POOL = ["🍎", "🍌", "🍇", "🍒", "🥝", "🍑", "🍍", "🥑", "🍉", "🍓"]


def build_keyboard(session_id: int, options: list[str]) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(text=option, callback_data=f"captcha:{session_id}:{index}")
        for index, option in enumerate(options)
    ]
    rows = [buttons[index : index + 2] for index in range(0, len(buttons), 2)]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _build_challenge(mode: str) -> tuple[str, list[str], int]:
    if mode == "button":
        return "Нажмите кнопку ниже, чтобы подтвердить, что вы человек.", ["✅ Я не бот"], 0
    if mode == "math":
        a = secrets.randbelow(8) + 2
        b = secrets.randbelow(8) + 1
        correct = a + b
        values = {correct}
        while len(values) < 4:
            values.add(max(1, correct + secrets.randbelow(9) - 4))
        options = [str(value) for value in values]
        options.sort()
        index = options.index(str(correct))
        return f"Сколько будет {a} + {b}?", options, index

    pool = EMOJI_POOL.copy()
    secrets.SystemRandom().shuffle(pool)
    options = pool[:4]
    index = secrets.randbelow(len(options))
    return f"Нажмите {options[index]}, чтобы подтвердить, что вы человек.", options, index


async def create_captcha(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    user: User,
    member: ChatMember,
) -> CaptchaSession | None:
    cfg = merged_config(settings, "captcha")
    if not cfg.enabled:
        return None

    prompt, options, correct_index = _build_challenge(cfg.mode)
    captcha = CaptchaSession(
        chat_id=chat.id,
        user_id=user.id,
        prompt=prompt,
        correct_index=correct_index,
        options=options,
        expires_at=now_utc() + timedelta(seconds=cfg.timeout_seconds),
    )
    session.add(captcha)
    await session.flush()

    restricted = True
    if cfg.restrict_on_join:
        restricted = await moderation.restrict_member(bot, chat.tg_id, user.tg_id, None)
    try:
        message = await bot.send_message(
            chat.tg_id,
            f"{mention_html(user.tg_id, user.first_name)},\n\n"
            f"{prompt}\n\n"
            f"⏳ {format_duration(cfg.timeout_seconds)}",
            parse_mode="HTML",
            reply_markup=build_keyboard(captcha.id, options),
        )
    except TelegramAPIError:
        captcha.status = "failed"
        return None
    captcha.message_id = message.message_id
    if not restricted:
        captcha.options = options
    await session.flush()
    return captcha


async def handle_captcha_callback(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    user: User,
    session_id: int,
    answer_index: int,
) -> dict:
    cfg = merged_config(settings, "captcha")
    captcha = await session.get(CaptchaSession, session_id)
    if captcha is None or captcha.chat_id != chat.id or captcha.user_id != user.id:
        return {"ok": False, "reason": "not_found"}
    if captcha.status != "pending":
        return {"ok": False, "reason": captcha.status}
    if captcha.expires_at < now_utc():
        captcha.status = "expired"
        return {"ok": False, "reason": "expired"}

    if answer_index == captcha.correct_index:
        captcha.status = "solved"
        captcha.solved_at = now_utc()
        await moderation.unrestrict_member(bot, chat.tg_id, user.tg_id)
        await _edit(bot, chat.tg_id, captcha.message_id, "✅ Проверка пройдена. Добро пожаловать!")
        return {"ok": True, "solved": True}

    captcha.attempts += 1
    remaining = max(0, cfg.attempts - captcha.attempts)
    if captcha.attempts >= cfg.attempts:
        captcha.status = "failed"
        await _punish(bot, session, chat, settings, user, reason="Не пройдена капча")
        await _edit(
            bot,
            chat.tg_id,
            captcha.message_id,
            "❌ Проверка не пройдена. Вы исключены из чата.",
        )
        return {"ok": False, "solved": False, "reason": "failed"}

    await _edit(
        bot,
        chat.tg_id,
        captcha.message_id,
        f"❌ Неверно. Осталось попыток: {remaining}.\n\n{captcha.prompt}",
        reply_markup=build_keyboard(captcha.id, captcha.options),
    )
    return {"ok": False, "solved": False, "reason": "wrong", "remaining": remaining}


async def _edit(
    bot: Bot,
    tg_chat_id: int,
    message_id: int | None,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    if message_id is None:
        return
    try:
        await bot.edit_message_text(
            text=text,
            chat_id=tg_chat_id,
            message_id=message_id,
            reply_markup=reply_markup,
        )
    except TelegramAPIError:
        pass


async def _punish(
    bot: Bot,
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    user: User,
    *,
    reason: str,
) -> None:
    cfg = merged_config(settings, "captcha")
    member = await moderation.find_target(session, chat.id, user.tg_id)
    _, chat_member = member
    if chat_member is None:
        return
    if cfg.action == "ban":
        await moderation.ban(
            bot,
            session,
            chat,
            user,
            chat_member,
            reason=reason,
            source="captcha",
        )
    else:
        await moderation.kick(
            bot,
            session,
            chat,
            user,
            chat_member,
            reason=reason,
            source="captcha",
        )


async def expire_captchas(bot: Bot, session: AsyncSession, limit: int = 50) -> int:
    rows = (
        await session.execute(
            select(CaptchaSession)
            .where(CaptchaSession.status == "pending", CaptchaSession.expires_at < now_utc())
            .limit(limit)
        )
    ).scalars()
    count = 0
    for captcha in rows:
        chat = await session.get(Chat, captcha.chat_id)
        user = await session.get(User, captcha.user_id)
        if chat is None or user is None:
            captcha.status = "expired"
            continue
        settings = await session.get(ChatSettings, chat.id)
        if settings is None:
            captcha.status = "expired"
            continue
        captcha.status = "expired"
        await _punish(bot, session, chat, settings, user, reason="Истекло время капчи")
        await _edit(bot, chat.tg_id, captcha.message_id, "⌛ Время проверки истекло.")
        count += 1
    return count
