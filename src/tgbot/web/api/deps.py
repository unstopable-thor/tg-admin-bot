from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from tgbot.context import AppContext
from tgbot.db.models import Chat
from tgbot.web.auth import (
    CtxDep,
    DbDep,
    OwnerDep,
    SettingsDep,
    UserDep,
    check_chat_access,
    get_chat_or_404,
)

__all__ = [
    "AppContext",
    "ChatDep",
    "ChatWriteDep",
    "CtxDep",
    "DbDep",
    "OwnerDep",
    "SettingsDep",
    "UserDep",
]


async def _chat_read(chat_id: int, session: DbDep, user: UserDep) -> Chat:
    chat = await get_chat_or_404(session, chat_id)
    await check_chat_access(session, user, chat, write=False)
    return chat


async def _chat_write(chat_id: int, session: DbDep, user: UserDep) -> Chat:
    chat = await get_chat_or_404(session, chat_id)
    await check_chat_access(session, user, chat, write=True)
    return chat


ChatDep = Annotated[Chat, Depends(_chat_read)]
ChatWriteDep = Annotated[Chat, Depends(_chat_write)]
