from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from tgbot.utils.text import normalize_for_match


@dataclass
class FloodViolation:
    kind: str
    detail: str
    count: int


class AntiFloodTracker:
    """In-memory sliding-window flood/duplicate detector (single-process deployment)."""

    def __init__(self) -> None:
        self.messages: dict[tuple[int, int], deque[float]] = defaultdict(deque)
        self.hashes: dict[tuple[int, int], deque[tuple[str, float]]] = defaultdict(deque)
        self.mentions: dict[tuple[int, int], deque[float]] = defaultdict(deque)

    def check(
        self,
        *,
        chat_id: int,
        user_id: int,
        text: str,
        mentions_count: int,
        window_seconds: int,
        max_messages: int,
        duplicate_count: int,
        duplicate_window_seconds: int,
        max_mentions: int,
        now: float | None = None,
    ) -> FloodViolation | None:
        now = now or time.monotonic()
        key = (chat_id, user_id)

        window = self.messages[key]
        while window and now - window[0] > window_seconds:
            window.popleft()
        window.append(now)
        if len(window) > max_messages:
            return FloodViolation("rate", f"{len(window)} сообщений за {window_seconds} с", len(window))

        if max_mentions > 0 and mentions_count > max_mentions:
            return FloodViolation("mentions", f"{mentions_count} упоминаний", mentions_count)

        normalized = normalize_for_match(text)[:500]
        if normalized and duplicate_count > 1:
            hashes = self.hashes[key]
            while hashes and now - hashes[0][1] > duplicate_window_seconds:
                hashes.popleft()
            hashes.append((normalized, now))
            same = sum(1 for value, _ in hashes if value == normalized)
            if same >= duplicate_count:
                return FloodViolation("duplicate", f"повтор одного сообщения {same} раз", same)
        return None

    def cleanup(self, max_age_seconds: int = 3600) -> None:
        cutoff = time.monotonic() - max_age_seconds
        for store in (self.messages, self.mentions):
            for key in list(store):
                while store[key] and store[key][0] < cutoff:
                    store[key].popleft()
                if not store[key]:
                    store.pop(key, None)
        for key in list(self.hashes):
            while self.hashes[key] and self.hashes[key][0][1] < cutoff:
                self.hashes[key].popleft()
            if not self.hashes[key]:
                self.hashes.pop(key, None)


def count_mentions(text: str, entities: list | None = None) -> int:
    if entities:
        return sum(1 for entity in entities if getattr(entity, "type", "") == "mention")
    return len(re.findall(r"@[A-Za-z0-9_]{4,32}", text or ""))


tracker = AntiFloodTracker()
