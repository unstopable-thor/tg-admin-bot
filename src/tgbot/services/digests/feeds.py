from __future__ import annotations

import asyncio
import calendar
import html
import ipaddress
import re
import socket
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import feedparser
import httpx

from tgbot.services.digests import DigestFacts, DigestUnavailable

MAX_FEED_BYTES = 2 * 1024 * 1024
_TAG_RE = re.compile(r"<[^>]+>")


def _plain(value: str | None, limit: int = 500) -> str:
    text = html.unescape(_TAG_RE.sub(" ", value or ""))
    return " ".join(text.split())[:limit]


async def _is_public_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return False
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    return True


async def fetch_feeds(
    urls: list[str], *, max_items: int = 5, hours: int = 24, kind: str = "moto_news"
) -> DigestFacts:
    if not urls:
        raise DigestUnavailable("Не заданы RSS-источники")
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=hours)
    items: list[dict[str, str]] = []
    all_items: list[dict[str, str]] = []
    sources: list[dict[str, str]] = []
    errors: list[str] = []
    async with httpx.AsyncClient(
        timeout=15,
        follow_redirects=True,
        headers={"User-Agent": "TGAdminBot/1.0 (+digest)"},
    ) as client:
        for url in urls[:10]:
            if not await _is_public_url(url):
                errors.append(f"{url}: небезопасный адрес")
                continue
            try:
                response = await client.get(url)
                response.raise_for_status()
                if len(response.content) > MAX_FEED_BYTES:
                    raise ValueError("слишком большой RSS")
                parsed = feedparser.parse(response.content)
            except Exception as exc:  # noqa: BLE001 - one feed must not kill digest
                errors.append(f"{url}: {exc}")
                continue
            feed_title = _plain(parsed.feed.get("title"), 80) or urlparse(url).hostname or "RSS"
            if not parsed.entries:
                errors.append(f"{url}: пустая лента")
                continue
            sources.append({"title": feed_title, "url": url})
            for entry in parsed.entries:
                title = _plain(entry.get("title"), 220)
                link = entry.get("link") or ""
                if not title or not link.startswith(("http://", "https://")):
                    continue
                published = entry.get("published_parsed") or entry.get("updated_parsed")
                published_at: datetime | None = None
                if published:
                    published_at = datetime.fromtimestamp(calendar.timegm(published), tz=UTC)
                if published_at is not None and published_at < cutoff:
                    all_items.append(
                        {
                            "title": title,
                            "summary": _plain(entry.get("summary"), 600),
                            "url": link[:1000],
                            "source": feed_title,
                            "published": published_at.isoformat(),
                        }
                    )
                    continue
                all_items.append(
                    {
                        "title": title,
                        "summary": _plain(entry.get("summary"), 600),
                        "url": link[:1000],
                        "source": feed_title,
                        "published": published_at.isoformat() if published_at else "",
                    }
                )
                items.append(
                    {
                        "title": title,
                        "summary": _plain(entry.get("summary"), 600),
                        "url": link[:1000],
                        "source": feed_title,
                        "published": published_at.isoformat() if published_at else "",
                    }
                )
    fallback = not items
    if not items:
        items = all_items
    if not items:
        raise DigestUnavailable("В RSS нет материалов" + (f" ({'; '.join(errors[:2])})" if errors else ""))
    items.sort(key=lambda item: item["published"], reverse=True)
    return DigestFacts(
        kind=kind,
        date_label=now.astimezone().strftime("%d.%m.%Y"),
        payload={
            "items": items[: max(1, min(max_items, 10))],
            "period_hours": hours,
            "fallback": fallback,
        },
        sources=sources,
    )
