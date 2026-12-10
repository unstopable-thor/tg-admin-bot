from __future__ import annotations

from fastapi import APIRouter

from tgbot.web.api import (
    ai,
    analytics,
    auth,
    chats,
    digests,
    events,
    gamification,
    invites,
    posts,
    system,
    tagging,
    userbot,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(chats.router)
api_router.include_router(digests.router)
api_router.include_router(tagging.router)
api_router.include_router(analytics.router)
api_router.include_router(posts.router)
api_router.include_router(ai.router)
api_router.include_router(gamification.router)
api_router.include_router(invites.router)
api_router.include_router(userbot.router)
api_router.include_router(system.router)
api_router.include_router(events.router)

__all__ = ["api_router"]
