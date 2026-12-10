from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from tgbot.schemas.digests import DIGEST_KINDS


class DigestUnavailable(RuntimeError):
    """Raised when a digest cannot be built from real data."""


@dataclass
class DigestFacts:
    kind: str
    date_label: str
    payload: dict[str, Any]
    sources: list[dict[str, str]]

    def as_prompt(self) -> str:
        import json

        return json.dumps(
            {
                "kind": self.kind,
                "date": self.date_label,
                "data": self.payload,
                "sources": self.sources,
            },
            ensure_ascii=False,
            indent=2,
        )


def ensure_kind(kind: str) -> str:
    if kind not in DIGEST_KINDS:
        raise DigestUnavailable("Неизвестный тип дайджеста")
    return kind


def now_label(value: datetime) -> str:
    return value.strftime("%d.%m.%Y")
