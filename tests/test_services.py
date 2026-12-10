from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from tgbot.config import Settings
from tgbot.db.models import Chat, ChatMember, ChatSettings, Reward, TagSelection, User
from tgbot.schemas.settings import ChatSettingsPatch
from tgbot.services import activity, posts, rewards, tagging
from tgbot.services.common import update_settings
from tgbot.services.ranks import seed_ranks
from tgbot.services.seed import seed_globals
from tgbot.utils.time import now_utc


async def make_chat(session, settings: Settings, *, title: str = "Test Chat") -> tuple[Chat, ChatSettings]:
    await seed_globals(session, settings)
    chat = Chat(tg_id=-1001234567890, type="supergroup", title=title)
    session.add(chat)
    await session.flush()
    chat_settings = ChatSettings(chat_id=chat.id)
    session.add(chat_settings)
    await session.flush()
    await seed_ranks(session, chat.id)
    return chat, chat_settings


async def make_member(session, chat: Chat, tg_id: int, name: str, *, last_activity=None, points: int = 0):
    user = User(tg_id=tg_id, first_name=name)
    session.add(user)
    await session.flush()
    member = ChatMember(
        chat_id=chat.id,
        user_id=user.id,
        points=points,
        last_activity_at=last_activity,
        joined_at=now_utc() - timedelta(days=60),
    )
    session.add(member)
    await session.flush()
    return user, member


@pytest.mark.asyncio
async def test_settings_patch_merges_defaults_and_validates(session, settings):
    chat, chat_settings = await make_chat(session, settings)
    patch = ChatSettingsPatch(
        welcome_text="Hi {name}",
        restrictions={"require_username": True},
        stopwords=["bad"],
    )
    updated = await update_settings(session, chat, patch, actor_id="1")
    assert updated.welcome_text == "Hi {name}"
    assert updated.restrictions["require_username"] is True
    assert updated.restrictions["warn_limit"] == 3
    assert updated.stopwords == ["bad"]
    assert updated.settings_version == 2


@pytest.mark.asyncio
async def test_activity_points_streak_achievements(session, settings):
    chat, chat_settings = await make_chat(session, settings)
    chat_settings.gamification = {
        **chat_settings.gamification,
        "enabled": True,
        "points_per_message": 1,
        "cooldown_seconds": 0,
        "daily_cap": 0,
        "streak_bonus": True,
    }
    user, member = await make_member(session, chat, 777, "Alice")
    start = datetime(2026, 1, 1, 12, 0)
    result = await activity.record_activity(
        session,
        chat,
        user,
        member,
        chat_settings,
        tg_message_id=1,
        text="hello",
        at=start,
    )
    assert result.points_added >= 1
    assert member.messages_count == 1
    assert result.streak_days == 1
    assert any(item.code == "first_message" for item in result.new_achievements)
    assert member.points >= 6

    second = await activity.record_activity(
        session,
        chat,
        user,
        member,
        chat_settings,
        tg_message_id=2,
        text="hello again",
        at=start + timedelta(minutes=1),
    )
    assert second.streak_days == 1
    assert member.messages_count == 2
    rows = (await session.execute(select(activity.ActivityDaily))).scalars().all()
    assert sum(row.messages for row in rows) == 2


@pytest.mark.asyncio
async def test_tagging_audiences(session, settings):
    chat, chat_settings = await make_chat(session, settings)
    chat_settings.tagging = {**chat_settings.tagging, "active_days": 7}
    active_user, _ = await make_member(session, chat, 1, "Active", last_activity=now_utc())
    inactive_user, _ = await make_member(
        session, chat, 2, "Inactive", last_activity=now_utc() - timedelta(days=10)
    )
    silent_user, _ = await make_member(session, chat, 3, "Silent", last_activity=None)
    session.add(TagSelection(chat_id=chat.id, user_id=active_user.id))

    active = await tagging.audience_members(session, chat.id, "active", chat_settings)
    inactive = await tagging.audience_members(session, chat.id, "inactive", chat_settings)
    selected = await tagging.audience_members(session, chat.id, "selected", chat_settings)
    assert {user.tg_id for _, user in active} == {1}
    assert {user.tg_id for _, user in inactive} == {2, 3}
    assert {user.tg_id for _, user in selected} == {1}
    assert {user.tg_id for user in [inactive_user, silent_user]} == {2, 3}


def test_post_schedule_helpers():
    run_at = datetime(2026, 1, 1, 10, 0)
    post = posts.ScheduledPost(
        title="x",
        content_html="<b>hi</b>",
        schedule_kind="once",
        run_at=run_at,
        timezone="Europe/Moscow",
    )
    assert posts.compute_next_run(post, base=datetime(2026, 1, 1, 9, 0)) == run_at
    posts.schedule_post(post, base=datetime(2026, 1, 1, 9, 0))
    assert post.status == "scheduled"
    assert post.next_run_at == run_at

    interval = posts.ScheduledPost(
        title="i",
        schedule_kind="interval",
        interval_seconds=3600,
        run_at=datetime(2026, 1, 1, 9, 0),
        next_run_at=datetime(2026, 1, 1, 9, 0),
    )
    nxt = posts.compute_next_run(interval, base=datetime(2026, 1, 1, 9, 30))
    assert nxt == datetime(2026, 1, 1, 10, 0)

    keyboard = posts.build_buttons([[{"label": "Open", "url": "https://example.com"}]])
    assert keyboard is not None
    assert keyboard.inline_keyboard[0][0].url == "https://example.com"


@pytest.mark.asyncio
async def test_private_ai_chat_is_reused_and_enabled(session, settings):
    from tgbot.bot.handlers.ai import _private_ai_chat
    from tgbot.services.common import merged_config

    await seed_globals(session, settings)
    user = User(tg_id=555, first_name="Private")
    session.add(user)
    await session.flush()
    chat, chat_settings = await _private_ai_chat(session, user)
    assert chat.type == "private"
    assert chat.tg_id == user.tg_id
    assert merged_config(chat_settings, "ai").enabled is True
    same_chat, same_settings = await _private_ai_chat(session, user)
    assert same_chat.id == chat.id
    assert same_settings.chat_id == chat_settings.chat_id


@pytest.mark.asyncio
async def test_reward_redemption_and_fulfillment(session, settings):
    chat, chat_settings = await make_chat(session, settings)
    user, member = await make_member(session, chat, 42, "Bob", points=100)
    reward = Reward(chat_id=chat.id, title="Title", cost_points=50, kind="title", payload={"title": "Hero"})
    session.add(reward)
    await session.flush()
    result = await rewards.redeem(session, chat, user, member, reward)
    assert result["ok"] is True
    assert member.points == 50
    redemption = result["redemption"]
    done = await rewards.fulfill(session, redemption, approved=True, actor_id=1)
    assert done["ok"] is True
    assert member.custom_title == "Hero"
    assert redemption.status == "fulfilled"
