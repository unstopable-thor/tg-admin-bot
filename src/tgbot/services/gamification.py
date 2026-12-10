from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import (
    Achievement,
    ActivityDaily,
    Chat,
    ChatMember,
    ChatSettings,
    ReputationVote,
    Season,
    SeasonScore,
    Streak,
    User,
    UserAchievement,
)
from tgbot.services.common import merged_config
from tgbot.services.ranks import sync_rank
from tgbot.utils.time import local_day, now_utc


@dataclass
class ActivityResult:
    points_added: int = 0
    streak_days: int = 0
    new_achievements: list[Achievement] = field(default_factory=list)
    old_rank_name: str | None = None
    new_rank_name: str | None = None
    is_new_day: bool = False


async def _get_or_create_daily(
    session: AsyncSession, chat_id: int, user_id: int, day: date, at: datetime
) -> ActivityDaily:
    row = await session.get(ActivityDaily, (chat_id, user_id, day))
    if row is None:
        row = ActivityDaily(
            chat_id=chat_id,
            user_id=user_id,
            day=day,
            messages=0,
            chars=0,
            first_at=at,
            last_at=at,
        )
        session.add(row)
    row.messages += 1
    row.last_at = at
    if row.first_at is None:
        row.first_at = at
    return row


async def _update_streak(
    session: AsyncSession, chat: Chat, user_id: int, today: date, cfg
) -> tuple[Streak, bool]:
    streak = await session.get(Streak, (chat.id, user_id))
    is_new_day = False
    if streak is None:
        streak = Streak(
            chat_id=chat.id,
            user_id=user_id,
            current_days=1,
            longest_days=1,
            last_active_day=today,
        )
        session.add(streak)
        is_new_day = True
    elif streak.last_active_day == today:
        pass
    elif streak.last_active_day == today - timedelta(days=1):
        streak.current_days += 1
        streak.longest_days = max(streak.longest_days, streak.current_days)
        streak.last_active_day = today
        is_new_day = True
    else:
        streak.current_days = 1
        streak.last_active_day = today
        streak.longest_days = max(streak.longest_days, 1)
        is_new_day = True
    return streak, is_new_day


async def _invite_count(session: AsyncSession, chat_id: int, tg_user_id: int) -> int:
    result = await session.execute(
        select(func.count(ChatMember.id)).where(
            ChatMember.chat_id == chat_id, ChatMember.invited_by == tg_user_id
        )
    )
    return int(result.scalar_one() or 0)


async def evaluate_achievements(
    session: AsyncSession,
    chat: Chat,
    user: User,
    member: ChatMember,
    streak: Streak,
    *,
    today_messages: int,
) -> list[Achievement]:
    definitions = (
        await session.execute(select(Achievement).where(Achievement.is_active.is_(True)))
    ).scalars()
    unlocked_ids = {
        row[0]
        for row in (
            await session.execute(
                select(UserAchievement.achievement_id).where(
                    UserAchievement.chat_id == chat.id, UserAchievement.user_id == user.id
                )
            )
        ).all()
    }
    newly: list[Achievement] = []
    invites: int | None = None
    days_in_chat = max(0, (now_utc() - member.joined_at).days) if member.joined_at else 0

    for achievement in definitions:
        if achievement.id in unlocked_ids:
            continue
        condition = achievement.condition or {}
        kind = condition.get("type")
        value = int(condition.get("value", 0))
        matches = False
        if kind == "messages_total":
            matches = member.messages_count >= value
        elif kind == "messages_in_day":
            matches = today_messages >= value
        elif kind == "streak_days":
            matches = streak.current_days >= value
        elif kind == "reputation":
            matches = member.reputation >= value
        elif kind == "days_in_chat":
            matches = days_in_chat >= value
        elif kind == "invites":
            if invites is None:
                invites = await _invite_count(session, chat.id, user.tg_id)
            matches = invites >= value
        elif kind == "manual":
            matches = False
        else:
            matches = False
        if not matches:
            continue
        session.add(
            UserAchievement(
                user_id=user.id,
                chat_id=chat.id,
                achievement_id=achievement.id,
            )
        )
        if achievement.points_reward:
            member.points += achievement.points_reward
        newly.append(achievement)
    if newly:
        await session.flush()
    return newly


async def _active_season(session: AsyncSession, chat_id: int, at: datetime) -> Season | None:
    result = await session.execute(
        select(Season)
        .where(
            Season.chat_id == chat_id,
            Season.status == "active",
            Season.starts_at <= at,
            Season.ends_at >= at,
        )
        .order_by(Season.starts_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _add_season_points(session: AsyncSession, chat_id: int, user_id: int, points: int) -> None:
    if points <= 0:
        return
    season = await _active_season(session, chat_id, now_utc())
    if season is None:
        return
    row = await session.get(SeasonScore, (season.id, user_id))
    if row is None:
        row = SeasonScore(season_id=season.id, user_id=user_id, points=0)
        session.add(row)
    row.points += points


async def record_message_activity(
    session: AsyncSession,
    chat: Chat,
    user: User,
    member: ChatMember,
    settings: ChatSettings,
    *,
    text_length: int = 0,
    at: datetime | None = None,
) -> ActivityResult:
    at = at or now_utc()
    tz = settings.timezone
    today = local_day(at, tz)
    cfg = merged_config(settings, "gamification")
    row = await _get_or_create_daily(session, chat.id, user.id, today, at)
    row.chars += max(0, text_length)

    member.messages_count += 1
    member.last_activity_at = at
    member.last_message_at = at
    member.inactivity_warned_at = None

    result = ActivityResult()
    if not cfg.enabled:
        return result

    points_per_message = max(0, cfg.points_per_message)
    if points_per_message:
        cooldown_ok = (
            member.last_points_at is None
            or (at - member.last_points_at).total_seconds() >= cfg.cooldown_seconds
        )
        cap_ok = cfg.daily_cap == 0 or (row.messages * points_per_message) <= cfg.daily_cap
        if cooldown_ok and cap_ok:
            member.points += points_per_message
            member.last_points_at = at
            result.points_added = points_per_message

    streak, is_new_day = await _update_streak(session, chat, user.id, today, cfg)
    result.streak_days = streak.current_days
    result.is_new_day = is_new_day
    if cfg.streak_bonus and is_new_day and streak.current_days in {7, 30, 100, 365}:
        bonus = 5
        member.points += bonus
        result.points_added += bonus

    await _add_season_points(session, chat.id, user.id, result.points_added)

    old_rank, new_rank = await sync_rank(session, chat.id, member)
    result.old_rank_name = f"{old_rank.emoji} {old_rank.name}".strip() if old_rank else None
    result.new_rank_name = f"{new_rank.emoji} {new_rank.name}".strip() if new_rank else None

    unlocked = await evaluate_achievements(session, chat, user, member, streak, today_messages=row.messages)
    if unlocked:
        await sync_rank(session, chat.id, member)
        result.new_achievements = unlocked
    return result


async def apply_reputation_vote(
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    *,
    voter: User,
    message_tg_id: int,
    value: int,
    target_tg_id: int | None = None,
) -> dict:
    cfg = merged_config(settings, "gamification")
    if not cfg.enabled or not cfg.reputation_enabled:
        return {"ok": False, "reason": "disabled"}
    if value not in {-1, 1}:
        return {"ok": False, "reason": "bad_value"}

    target: User | None = None
    if target_tg_id is not None:
        target = (
            await session.execute(select(User).where(User.tg_id == int(target_tg_id)))
        ).scalar_one_or_none()
    if target is None:
        from tgbot.db.models import Message

        message = (
            await session.execute(
                select(Message).where(Message.chat_id == chat.id, Message.tg_message_id == message_tg_id)
            )
        ).scalar_one_or_none()
        if message is None or message.user_id is None:
            return {"ok": False, "reason": "message_not_found"}
        target = await session.get(User, message.user_id)
    if target is None:
        return {"ok": False, "reason": "target_not_found"}
    if target.id == voter.id:
        return {"ok": False, "reason": "self_vote"}

    existing = (
        await session.execute(
            select(ReputationVote).where(
                ReputationVote.chat_id == chat.id,
                ReputationVote.voter_id == voter.id,
                ReputationVote.message_tg_id == message_tg_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {"ok": False, "reason": "already_voted"}
    if cfg.rep_daily_limit:
        since = now_utc() - timedelta(days=1)
        votes_today = (
            await session.execute(
                select(func.count(ReputationVote.id)).where(
                    ReputationVote.chat_id == chat.id,
                    ReputationVote.voter_id == voter.id,
                    ReputationVote.created_at >= since,
                )
            )
        ).scalar_one()
        if int(votes_today or 0) >= cfg.rep_daily_limit:
            return {"ok": False, "reason": "daily_limit"}

    session.add(
        ReputationVote(
            chat_id=chat.id,
            voter_id=voter.id,
            target_id=target.id,
            message_tg_id=message_tg_id,
            value=value,
        )
    )
    member = (
        await session.execute(
            select(ChatMember).where(ChatMember.chat_id == chat.id, ChatMember.user_id == target.id)
        )
    ).scalar_one_or_none()
    if member is None:
        return {"ok": False, "reason": "target_not_member"}
    member.reputation = (member.reputation or 0) + value
    await session.flush()
    return {"ok": True, "score": member.reputation, "target": target}


async def close_season(session: AsyncSession, season: Season) -> list[dict]:
    scores = (
        await session.execute(
            select(SeasonScore, User)
            .join(User, User.id == SeasonScore.user_id)
            .where(SeasonScore.season_id == season.id)
            .order_by(SeasonScore.points.desc())
            .limit(3)
        )
    ).all()
    winners: list[dict[str, Any]] = [
        {"user": user, "points": score.points, "place": index + 1}
        for index, (score, user) in enumerate(scores)
    ]
    season.status = "closed"
    if winners:
        top1 = (
            await session.execute(select(Achievement).where(Achievement.code == "season_top1"))
        ).scalar_one_or_none()
        top3 = (
            await session.execute(select(Achievement).where(Achievement.code == "season_top3"))
        ).scalar_one_or_none()
        for winner in winners:
            achievement = top1 if winner["place"] == 1 else top3
            if achievement is None:
                continue
            exists = (
                await session.execute(
                    select(UserAchievement).where(
                        UserAchievement.chat_id == season.chat_id,
                        UserAchievement.user_id == winner["user"].id,
                        UserAchievement.achievement_id == achievement.id,
                    )
                )
            ).scalar_one_or_none()
            if exists is None:
                session.add(
                    UserAchievement(
                        user_id=winner["user"].id,
                        chat_id=season.chat_id,
                        achievement_id=achievement.id,
                    )
                )
    await session.flush()
    return winners


def season_leaderboard_query(season_id: int):
    return (
        select(SeasonScore, User)
        .join(User, User.id == SeasonScore.user_id)
        .where(SeasonScore.season_id == season_id)
        .order_by(SeasonScore.points.desc())
    )
