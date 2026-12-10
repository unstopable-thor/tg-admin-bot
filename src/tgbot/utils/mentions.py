from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from tgbot.utils.text import escape_html


def mention_html(tg_id: int, name: str | None) -> str:
    safe_name = escape_html(name or f"id{tg_id}")
    return f'<a href="tg://user?id={int(tg_id)}">{safe_name}</a>'


def user_mention(user: Any) -> str:
    username = getattr(user, "username", None)
    if username:
        return f"@{username}"
    tg_id = getattr(user, "tg_id", None) or getattr(user, "id", 0)
    name = getattr(user, "display_name", None) or getattr(user, "first_name", None) or f"id{tg_id}"
    return mention_html(int(tg_id or 0), str(name))


def batch_mentions(users: Iterable[Any], batch_size: int = 5) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    size = max(1, min(int(batch_size), 50))
    for user in users:
        current.append(user_mention(user))
        if len(current) >= size:
            chunks.append(" ".join(current))
            current = []
    if current:
        chunks.append(" ".join(current))
    return chunks


def mentions_line(users: Iterable[Any], batch_size: int = 5) -> str:
    return "\n".join(batch_mentions(users, batch_size))
