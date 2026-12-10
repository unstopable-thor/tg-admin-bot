from __future__ import annotations

from datetime import timedelta

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.bot.helpers import command_args
from tgbot.db.models import (
    Achievement,
    Chat,
    ChatMember,
    ChatSettings,
    Rank,
    Reward,
    Season,
    SeasonScore,
    Streak,
    User,
    UserAchievement,
)
from tgbot.services import activity, gamification, rewards
from tgbot.services.common import merged_config
from tgbot.services.ranks import rank_label, top_members
from tgbot.utils.mentions import user_mention
from tgbot.utils.text import escape_html
from tgbot.utils.time import now_utc

router = Router(name="ranks")


async def _member_card(session: AsyncSession, chat: Chat, user: User, member: ChatMember) -> str:
    rank = await session.get(Rank, member.rank_id) if member.rank_id else None
    streak = await session.get(Streak, (chat.id, user.id))
    achievements = (
        await session.execute(
            select(func.count(UserAchievement.id)).where(
                UserAchievement.chat_id == chat.id, UserAchievement.user_id == user.id
            )
        )
    ).scalar_one()
    title = f"\n🏷 {escape_html(member.custom_title)}" if member.custom_title else ""
    return (
        f"👤 <b>{escape_html(user.display_name)}</b>{title}\n"
        f"🎖 Ранг: {escape_html(rank_label(rank))}\n"
        f"⭐ Очки: <b>{member.points}</b>\n"
        f"❤️ Репутация: {member.reputation}\n"
        f"🔥 Серия: {streak.current_days if streak else 0} дн. "
        f"(рекорд {streak.longest_days if streak else 0})\n"
        f"💬 Сообщений: {member.messages_count}\n"
        f"🏅 Достижений: {achievements}\n"
        f"⚠️ Предупреждений: {member.warnings_count}"
    )


@router.message(Command("me"))
async def cmd_me(
    message: Message,
    session: AsyncSession,
    chat: Chat | None,
    user: User | None = None,
    member: ChatMember | None = None,
) -> None:
    if chat is None or user is None or member is None:
        await message.reply("Команда доступна только в группе.")
        return
    if message.reply_to_message and message.reply_to_message.from_user:
        from tgbot.services.common import upsert_user
        from tgbot.services.permissions import get_member_by_tg

        target_user = await upsert_user(session, message.reply_to_message.from_user)
        target_member = await get_member_by_tg(session, chat.id, target_user.tg_id)
        if target_member is not None:
            user, member = target_user, target_member
    await message.reply(await _member_card(session, chat, user, member))


@router.message(Command("rank"))
async def cmd_rank(
    message: Message,
    session: AsyncSession,
    chat: Chat | None,
    user: User | None = None,
    member: ChatMember | None = None,
) -> None:
    if chat is None or user is None or member is None:
        return
    rank = await session.get(Rank, member.rank_id) if member.rank_id else None
    next_rank = (
        await session.execute(
            select(Rank)
            .where(Rank.chat_id == chat.id, Rank.min_points > member.points)
            .order_by(Rank.min_points.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    text = f"🎖 {escape_html(user.display_name)}: {escape_html(rank_label(rank))} — {member.points} очков."
    if next_rank:
        text += f"\nДо ранга «{escape_html(next_rank.name)}»: {next_rank.min_points - member.points}."
    await message.reply(text)


@router.message(Command("top"))
async def cmd_top(
    message: Message,
    session: AsyncSession,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
) -> None:
    if chat is None or chat_settings is None:
        return
    arg = command_args(message).lower()
    days = {"day": 1, "week": 7, "month": 30, "день": 1, "неделя": 7, "месяц": 30}.get(arg)
    since = now_utc() - timedelta(days=days) if days else None
    rows = await top_members(session, chat.id, limit=10, since=since)
    if not rows:
        await message.reply("Пока нет данных.")
        return
    title = {"day": "за день", "week": "за неделю", "month": "за месяц"}.get(arg, "за всё время")
    lines = [f"🏆 Топ участников {title}:"]
    for index, row in enumerate(rows, start=1):
        user = row["user"]
        suffix = f" — {row['score']}" if since else f" — {row['score']} очков"
        lines.append(f"{index}. {user_mention(user)}{suffix}")
    await message.reply("\n".join(lines))


@router.message(Command("stats"))
async def cmd_stats(message: Message, session: AsyncSession, chat: Chat | None) -> None:
    if chat is None:
        return
    members = (
        await session.execute(
            select(func.count(ChatMember.id)).where(
                ChatMember.chat_id == chat.id, ChatMember.is_bot.is_(False)
            )
        )
    ).scalar_one()
    today = await activity.activity_totals(session, chat.id, days=1)
    week = await activity.activity_totals(session, chat.id, days=7)
    await message.reply(
        f"📊 <b>{escape_html(chat.title)}</b>\n"
        f"👥 Участников в базе: {members}\n"
        f"💬 Сегодня: {today['messages']} сообщений, {today['active_users']} активных\n"
        f"📈 За 7 дней: {week['messages']} сообщений, {week['active_users']} активных"
    )


@router.message(Command("achievements"))
async def cmd_achievements(
    message: Message, session: AsyncSession, chat: Chat | None, user: User | None = None
) -> None:
    if chat is None or user is None:
        return
    all_defs = list(
        (await session.execute(select(Achievement).where(Achievement.is_active.is_(True)))).scalars()
    )
    unlocked = {
        row[0]
        for row in (
            await session.execute(
                select(UserAchievement.achievement_id).where(
                    UserAchievement.chat_id == chat.id, UserAchievement.user_id == user.id
                )
            )
        ).all()
    }
    lines = [f"🏅 Достижения {escape_html(user.display_name)}:"]
    for achievement in all_defs:
        mark = "✅" if achievement.id in unlocked else "🔒"
        lines.append(
            f"{mark} {escape_html(achievement.icon)} {escape_html(achievement.name)} — "
            f"{escape_html(achievement.description)}"
        )
    await message.reply("\n".join(lines[:40]))


@router.message(Command("streak"))
async def cmd_streak(
    message: Message, session: AsyncSession, chat: Chat | None, user: User | None = None
) -> None:
    if chat is None or user is None:
        return
    streak = await session.get(Streak, (chat.id, user.id))
    if streak is None:
        await message.reply("Серия пока не начата. Напишите сообщение!")
        return
    await message.reply(f"🔥 Серия: <b>{streak.current_days}</b> дн.\nРекорд: {streak.longest_days} дн.")


@router.message(Command("season"))
async def cmd_season(message: Message, session: AsyncSession, chat: Chat | None) -> None:
    if chat is None:
        return
    season = (
        await session.execute(
            select(Season)
            .where(Season.chat_id == chat.id, Season.status == "active")
            .order_by(Season.starts_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if season is None:
        await message.reply("Сейчас нет активного сезона.")
        return
    rows = (
        await session.execute(
            select(SeasonScore, User)
            .join(User, User.id == SeasonScore.user_id)
            .where(SeasonScore.season_id == season.id)
            .order_by(SeasonScore.points.desc())
            .limit(10)
        )
    ).all()
    lines = [f"🏁 Сезон «{escape_html(season.name)}» — до {season.ends_at:%d.%m.%Y}"]
    for index, (score, user) in enumerate(rows, start=1):
        lines.append(f"{index}. {user_mention(user)} — {score.points}")
    if not rows:
        lines.append("Пока нет очков.")
    await message.reply("\n".join(lines))


@router.message(Command("shop"))
async def cmd_shop(
    message: Message,
    session: AsyncSession,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
    member: ChatMember | None = None,
) -> None:
    if chat is None or chat_settings is None or member is None:
        return
    if not merged_config(chat_settings, "gamification").shop_enabled:
        await message.reply("Магазин наград выключен.")
        return
    items = await rewards.list_rewards(session, chat.id)
    if not items:
        await message.reply("Каталог наград пуст.")
        return
    lines = [f"🛍 Магазин наград (у вас {member.points} очков):"]
    for item in items:
        stock = f", осталось {item.stock}" if item.stock is not None else ""
        lines.append(f"#{item.id} — {escape_html(item.title)}: {item.cost_points} очков{stock}")
    lines.append("Купить: /redeem &lt;номер&gt;")
    await message.reply("\n".join(lines))


@router.message(Command("redeem"))
async def cmd_redeem(
    message: Message,
    session: AsyncSession,
    chat: Chat | None,
    user: User | None = None,
    member: ChatMember | None = None,
) -> None:
    if chat is None or user is None or member is None:
        return
    raw = command_args(message).strip()
    if not raw.isdigit():
        await message.reply("Укажите номер награды: /redeem 1")
        return
    reward = await session.get(Reward, int(raw))
    if reward is None or (reward.chat_id not in (None, chat.id)):
        await message.reply("Награда не найдена.")
        return
    result = await rewards.redeem(session, chat, user, member, reward)
    if not result["ok"]:
        reasons = {
            "not_enough_points": f"Не хватает {result.get('missing', 0)} очков.",
            "out_of_stock": "Награда закончилась.",
            "inactive": "Награда недоступна.",
        }
        await message.reply(reasons.get(result["reason"], "Не удалось."))
        return
    await message.reply(
        f"✅ Заявка на «{escape_html(reward.title)}» создана. Ожидайте подтверждения администратора."
    )


@router.message(Command("rep"))
async def cmd_rep(
    message: Message,
    session: AsyncSession,
    chat: Chat | None,
    chat_settings: ChatSettings | None,
    user: User | None = None,
) -> None:
    if chat is None or chat_settings is None or user is None:
        return
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответьте на сообщение участника, чтобы повысить репутацию.")
        return
    target = message.reply_to_message.from_user
    result = await gamification.apply_reputation_vote(
        session,
        chat,
        chat_settings,
        voter=user,
        message_tg_id=message.reply_to_message.message_id,
        value=1,
        target_tg_id=target.id,
    )
    if not result["ok"]:
        reasons = {
            "self_vote": "Нельзя повышать репутацию себе.",
            "already_voted": "За это сообщение уже голосовали.",
            "daily_limit": "Дневной лимит голосов исчерпан.",
            "disabled": "Репутация выключена.",
        }
        await message.reply(reasons.get(result["reason"], "Не удалось."))
        return
    await message.reply(f"❤️ Репутация {escape_html(target.first_name)}: {result['score']}")
