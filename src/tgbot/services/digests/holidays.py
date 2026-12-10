from __future__ import annotations

from datetime import date, datetime

import httpx

from tgbot.services.digests import DigestFacts, DigestUnavailable


async def fetch_holidays(day: date | None = None, *, when: datetime | None = None) -> DigestFacts:
    target = day or (when or datetime.now()).date()
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(f"https://date.nager.at/api/v3/PublicHolidays/{target.year}/RU")
            response.raise_for_status()
            rows = response.json()
    except Exception as exc:  # noqa: BLE001
        raise DigestUnavailable(f"Nager.Date: {exc}") from exc

    holidays = [
        {
            "name": row.get("localName") or row.get("name"),
            "name_en": row.get("name"),
            "date": row.get("date"),
            "types": row.get("types") or [],
        }
        for row in rows
        if row.get("date") == target.isoformat()
    ]
    return DigestFacts(
        kind="holidays",
        date_label=target.strftime("%d.%m.%Y"),
        payload={"holidays": holidays, "official": bool(holidays)},
        sources=[{"title": "Nager.Date", "url": "https://date.nager.at/"}],
    )
