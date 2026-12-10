from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
import respx

from tgbot.services.digests import DigestUnavailable
from tgbot.services.digests.feeds import fetch_feeds
from tgbot.services.digests.holidays import fetch_holidays
from tgbot.services.digests.traffic import fetch_traffic
from tgbot.services.digests.weather import fetch_weather


@respx.mock
@pytest.mark.asyncio
async def test_weather_normalizes_open_meteo():
    route = respx.get("https://api.open-meteo.com/v1/forecast").mock(
        return_value=httpx.Response(
            200,
            json={
                "current": {
                    "temperature_2m": -4.2,
                    "apparent_temperature": -8.1,
                    "weather_code": 71,
                    "wind_speed_10m": 5.5,
                },
                "daily": {
                    "temperature_2m_max": [-1.0],
                    "temperature_2m_min": [-7.0],
                    "precipitation_probability_max": [70],
                },
            },
        )
    )
    facts = await fetch_weather(["Москва", "Химки"])
    assert route.call_count == 2
    assert facts.kind == "weather"
    assert len(facts.payload["cities"]) == 2
    assert facts.payload["cities"][0]["condition"] == "небольшой снег"


@respx.mock
@pytest.mark.asyncio
async def test_weather_raises_when_api_fails():
    respx.get("https://api.open-meteo.com/v1/forecast").mock(return_value=httpx.Response(500))
    with pytest.raises(DigestUnavailable):
        await fetch_weather(["Москва"])


@respx.mock
@pytest.mark.asyncio
async def test_holidays_filters_today():
    respx.get("https://date.nager.at/api/v3/PublicHolidays/2026/RU").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"date": "2026-12-10", "localName": "Тестовый праздник", "name": "Test", "types": ["Public"]},
                {"date": "2026-12-11", "localName": "Другой", "name": "Other", "types": ["Public"]},
            ],
        )
    )
    facts = await fetch_holidays(datetime(2026, 12, 10).date())
    assert facts.payload["official"] is True
    assert facts.payload["holidays"][0]["name"] == "Тестовый праздник"


@respx.mock
@pytest.mark.asyncio
async def test_traffic_normalizes_yandex_public_xml():
    xml = """<?xml version="1.0" encoding="utf-8"?>
    <info><traffic><region id="213"><url>https://yandex.ru/maps/213/moscow/probki</url>
    <level>5</level><icon>yellow</icon><time>12:47</time><hint lang="ru">Движение плотное</hint>
    </region></traffic></info>"""
    respx.get(url__startswith="https://export.yandex.ru/bar/reginfo.xml").mock(
        return_value=httpx.Response(200, text=xml)
    )
    facts = await fetch_traffic("")
    assert facts.payload["score"] == 5
    assert facts.payload["hint"] == "Движение плотное"


@respx.mock
@pytest.mark.asyncio
async def test_feeds_parse_and_filter(monkeypatch):
    now = datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S +0000")
    rss = f"""<?xml version="1.0"?>
    <rss version="2.0"><channel><title>Moto News</title>
      <item><title>Новый мотоцикл</title><link>https://example.com/moto</link>
        <description>Коротко о новинке</description><pubDate>{now}</pubDate></item>
    </channel></rss>"""
    respx.get("https://example.com/rss").mock(return_value=httpx.Response(200, text=rss))

    async def allow(_url: str) -> bool:
        return True

    monkeypatch.setattr("tgbot.services.digests.feeds._is_public_url", allow)
    facts = await fetch_feeds(["https://example.com/rss"], kind="moto_news")
    assert facts.kind == "moto_news"
    assert facts.payload["items"][0]["title"] == "Новый мотоцикл"


@respx.mock
@pytest.mark.asyncio
async def test_traffic_error_does_not_leak_api_key():
    respx.get(url__startswith="https://export.yandex.ru/bar/reginfo.xml").mock(
        return_value=httpx.Response(404, text="not found")
    )
    with pytest.raises(DigestUnavailable) as error:
        await fetch_traffic("secret-traffic-key")
    assert "secret-traffic-key" not in str(error.value)
