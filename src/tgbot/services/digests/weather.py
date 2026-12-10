from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from tgbot.services.digests import DigestFacts, DigestUnavailable

CITY_COORDS: dict[str, tuple[float, float]] = {
    "Москва": (55.7558, 37.6173),
    "Подольск": (55.4312, 37.5447),
    "Химки": (55.8892, 37.4450),
    "Мытищи": (55.9116, 37.7308),
    "Балашиха": (55.7969, 37.9385),
    "Одинцово": (55.6789, 37.2639),
}

WEATHER_CODES: dict[int, str] = {
    0: "ясно",
    1: "преимущественно ясно",
    2: "переменная облачность",
    3: "облачно",
    45: "туман",
    48: "изморозь",
    51: "слабая морось",
    53: "морось",
    55: "сильная морось",
    61: "небольшой дождь",
    63: "дождь",
    65: "сильный дождь",
    66: "ледяной дождь",
    67: "сильный ледяной дождь",
    71: "небольшой снег",
    73: "снег",
    75: "сильный снег",
    77: "снежные зёрна",
    80: "небольшие ливни",
    81: "ливни",
    82: "сильные ливни",
    85: "снежные ливни",
    86: "сильные снежные ливни",
    95: "гроза",
    96: "гроза с градом",
    99: "сильная гроза с градом",
}


async def fetch_weather(cities: list[str] | None = None, *, when: datetime | None = None) -> DigestFacts:
    selected = cities or list(CITY_COORDS)
    if not selected:
        raise DigestUnavailable("Не заданы города для прогноза")
    rows: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        for city in selected[:10]:
            coords = CITY_COORDS.get(city)
            if coords is None:
                continue
            try:
                response = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": coords[0],
                        "longitude": coords[1],
                        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                        "timezone": "Europe/Moscow",
                        "forecast_days": 1,
                    },
                )
                response.raise_for_status()
                data = response.json()
            except Exception:  # noqa: BLE001 - one city must not kill the digest
                continue
            current = data.get("current") or {}
            daily = data.get("daily") or {}
            code = int(current.get("weather_code") or 0)
            rows.append(
                {
                    "city": city,
                    "temperature": current.get("temperature_2m"),
                    "feels_like": current.get("apparent_temperature"),
                    "min": (daily.get("temperature_2m_min") or [None])[0],
                    "max": (daily.get("temperature_2m_max") or [None])[0],
                    "precipitation_probability": (daily.get("precipitation_probability_max") or [None])[0],
                    "wind": current.get("wind_speed_10m"),
                    "condition": WEATHER_CODES.get(code, f"код {code}"),
                }
            )
    if not rows:
        raise DigestUnavailable("Open-Meteo не вернул данные")
    date_label = (when or datetime.now()).strftime("%d.%m.%Y")
    return DigestFacts(
        kind="weather",
        date_label=date_label,
        payload={"cities": rows},
        sources=[{"title": "Open-Meteo", "url": "https://open-meteo.com/"}],
    )
