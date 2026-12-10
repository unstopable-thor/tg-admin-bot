from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.config import Settings
from tgbot.db.models import Achievement, AiDigest, AppSetting, Chat, Rank, Reward, WebUser
from tgbot.domain.defaults import (
    DEFAULT_ACHIEVEMENTS,
    DEFAULT_REWARDS,
    GLOBAL_SETTINGS_DEFAULTS,
)
from tgbot.schemas.digests import (
    DEFAULT_DIGEST_SETTINGS,
    DIGEST_DEFAULT_TIMES,
    DIGEST_KINDS,
)
from tgbot.services.ranks import seed_ranks


async def seed_globals(session: AsyncSession, settings: Settings) -> None:
    achievements = (await session.execute(select(func.count(Achievement.id)))).scalar_one()
    if not achievements:
        for item in DEFAULT_ACHIEVEMENTS:
            session.add(Achievement(**item))
    else:
        existing = {row[0] for row in (await session.execute(select(Achievement.code))).all()}
        for item in DEFAULT_ACHIEVEMENTS:
            if item["code"] not in existing:
                session.add(Achievement(**item))

    rewards = (await session.execute(select(func.count(Reward.id)))).scalar_one()
    if not rewards:
        for item in DEFAULT_REWARDS:
            session.add(Reward(**item))

    for key, value in GLOBAL_SETTINGS_DEFAULTS.items():
        row = await session.get(AppSetting, key)
        if row is None:
            session.add(AppSetting(key=key, value=value))

    owner = (
        await session.execute(select(WebUser).where(WebUser.role == "owner").limit(1))
    ).scalar_one_or_none()
    if owner is None:
        tg_id = settings.owners[0] if settings.owners else None
        owner = WebUser(
            tg_id=tg_id,
            username=None,
            display_name="Владелец",
            role="owner",
            is_active=True,
        )
        session.add(owner)
    elif owner.tg_id is None and settings.owners:
        owner.tg_id = settings.owners[0]
    await session.flush()


async def seed_chat(session: AsyncSession, chat_id: int) -> None:
    count = (await session.execute(select(func.count(Rank.id)).where(Rank.chat_id == chat_id))).scalar_one()
    if not count:
        await seed_ranks(session, chat_id)
    existing = {
        row[0]
        for row in (await session.execute(select(AiDigest.kind).where(AiDigest.chat_id == chat_id))).all()
    }
    for kind in DIGEST_KINDS:
        if kind in existing:
            continue
        session.add(
            AiDigest(
                chat_id=chat_id,
                kind=kind,
                enabled=False,
                time_local=DIGEST_DEFAULT_TIMES[kind],
                timezone="Europe/Moscow",
                settings=DEFAULT_DIGEST_SETTINGS[kind],
            )
        )
    await session.flush()


async def seed_all(session: AsyncSession, settings: Settings) -> None:
    await seed_globals(session, settings)
    chats = (await session.execute(select(Chat.id).where(Chat.type != "private"))).scalars()
    for chat_id in chats:
        await seed_chat(session, chat_id)
    await session.flush()
