from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any

import httpx

from tgbot.services.digests import DigestFacts, DigestUnavailable

TRAFFIC_URL = "https://export.yandex.ru/bar/reginfo.xml?region=213&lang=ru"


async def fetch_traffic(api_key: str = "", *, when: datetime | None = None) -> DigestFacts:
    """Fetch Moscow traffic from Yandex's public traffic informer.

    The old api-maps traffic-info endpoint is retired; this public XML endpoint
    provides the same level/icon/hint without requiring a Maps API key.
    """
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(TRAFFIC_URL)
            response.raise_for_status()
            root = ET.fromstring(response.content)
    except Exception as exc:  # noqa: BLE001
        safe = str(exc).replace(api_key, "***") if api_key else str(exc)
        raise DigestUnavailable(f"Yandex Traffic: {safe[:300]}") from exc

    region = root.find("traffic/region")
    if region is None:
        raise DigestUnavailable("Yandex Traffic вернул пустой ответ")

    def text(tag: str) -> str | None:
        node = region.find(tag)
        return node.text.strip() if node is not None and node.text else None

    level = text("level")
    if level is None:
        raise DigestUnavailable("Yandex Traffic не вернул уровень пробок")
    hint = ""
    for node in region.findall("hint"):
        if node.get("lang") == "ru" and node.text:
            hint = node.text.strip()
            break
    payload: dict[str, Any] = {
        "score": int(level),
        "level": int(level),
        "icon": text("icon"),
        "hint": hint,
        "time": text("time"),
        "timestamp": text("timestamp"),
        "length": text("length"),
        "url": text("url") or "https://yandex.ru/maps/213/moscow/probki",
    }
    return DigestFacts(
        kind="traffic",
        date_label=(when or datetime.now()).strftime("%d.%m.%Y"),
        payload=payload,
        sources=[{"title": "Яндекс Карты — пробки", "url": payload["url"]}],
    )
