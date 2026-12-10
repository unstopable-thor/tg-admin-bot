from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from tgbot.services.digests import DigestFacts, DigestUnavailable


async def fetch_traffic(api_key: str, *, when: datetime | None = None) -> DigestFacts:
    if not api_key:
        raise DigestUnavailable("YANDEX_TRAFFIC_KEY не настроен")
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(
                "https://api-maps.yandex.ru/services/traffic-info/2.0/",
                params={
                    "apikey": api_key,
                    "ll": "37.6173,55.7558",
                    "z": 10,
                    "lang": "ru_RU",
                },
            )
            response.raise_for_status()
            data = response.json()
    except Exception as exc:  # noqa: BLE001
        safe = str(exc).replace(api_key, "***") if api_key else str(exc)
        raise DigestUnavailable(f"Yandex Traffic API: {safe[:300]}") from exc

    traffic = data.get("traffic") or (data.get("result") or {}).get("traffic") or {}
    if not isinstance(traffic, dict):
        traffic = {}
    score = traffic.get("score", traffic.get("level"))
    if score is None:
        raise DigestUnavailable("Yandex Traffic API вернул пустой ответ")
    payload: dict[str, Any] = {
        "score": score,
        "level": traffic.get("level"),
        "icon": traffic.get("icon"),
        "timestamp": traffic.get("timestamp") or (when or datetime.now()).isoformat(),
    }
    return DigestFacts(
        kind="traffic",
        date_label=(when or datetime.now()).strftime("%d.%m.%Y"),
        payload=payload,
        sources=[{"title": "Яндекс Карты — пробки", "url": "https://yandex.ru/maps/213/moscow/"}],
    )
