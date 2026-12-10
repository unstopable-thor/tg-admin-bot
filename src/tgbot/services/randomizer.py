from __future__ import annotations

import random
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Chat, ChatSettings, RandomDraw, User
from tgbot.services.tagging import Audience, audience_members
from tgbot.utils.time import now_utc


async def draw_winners(
    session: AsyncSession,
    chat: Chat,
    settings: ChatSettings,
    *,
    audience: Audience = "active",
    count: int = 1,
    actor_id: int | None = None,
    exclude_admins: bool = True,
    exclude_user_ids: set[int] | None = None,
    user_ids: list[int] | None = None,
) -> dict[str, Any]:
    pairs = await audience_members(session, chat.id, audience, settings, user_ids=user_ids)
    excluded = set(exclude_user_ids or set())
    candidates = []
    for member, user in pairs:
        if exclude_admins and member.status in {"administrator", "creator"}:
            continue
        if user.id in excluded:
            continue
        if member.muted_until is not None and member.muted_until > now_utc():
            continue
        candidates.append(user)
    if not candidates:
        return {"ok": False, "reason": "no_candidates", "winners": []}
    count = max(1, min(count, len(candidates), 20))
    winners = random.SystemRandom().sample(candidates, count)
    session.add(
        RandomDraw(
            chat_id=chat.id,
            audience=audience,
            winners=[
                {"user_id": user.id, "tg_id": user.tg_id, "name": user.display_name} for user in winners
            ],
            created_by_id=actor_id,
        )
    )
    await session.flush()
    return {"ok": True, "winners": winners, "candidates": len(candidates)}


def format_winners_text(winners: list[User]) -> str:
    from tgbot.utils.mentions import user_mention

    if not winners:
        return "Нет подходящих участников."
    lines = ["🎲 Результат розыгрыша:"]
    for index, user in enumerate(winners, start=1):
        lines.append(f"{index}. {user_mention(user)}")
    return "\n".join(lines)
