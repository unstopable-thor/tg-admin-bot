from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

URL_RE = re.compile(
    r"""(?ix)
    (?<![\w@])
    (
        (?:https?://|www\.)[^\s<>"'`]+
        |
        (?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+
        (?:[a-z]{2,24})
        (?::\d{2,5})?
        (?:/[^\s<>"'`]*)?
    )
    """
)

TELEGRAM_HOSTS = {"t.me", "telegram.me", "telegram.dog", "tlgg.ru", "tg.dev"}
SHORTENER_HOSTS = {
    "bit.ly",
    "tinyurl.com",
    "goo.gl",
    "t.co",
    "ow.ly",
    "is.gd",
    "buff.ly",
    "cutt.ly",
    "clck.ru",
    "vk.cc",
}


@dataclass(slots=True)
class LinkInfo:
    url: str
    domain: str
    is_invite: bool
    is_telegram: bool


def _normalize_obfuscated(text: str) -> str:
    text = text or ""
    text = re.sub(r"(?i)\bhxxps?://", "http://", text)
    text = re.sub(r"(?i)\[\.\]|\(\.\)|\{\.\}|\[dot\]|\(dot\)", ".", text)
    text = re.sub(r"(?i)\s+dot\s+", ".", text)
    text = re.sub(r"(?i)\s*\.\s*", ".", text)
    return text


def _entity_links(entities: Iterable[Any] | None) -> list[str]:
    result: list[str] = []
    for entity in entities or []:
        etype = getattr(entity, "type", None)
        if etype in {"url", "text_link"}:
            url = getattr(entity, "url", None)
            if url:
                result.append(str(url))
    return result


def extract_link_infos(text: str, entities: Iterable[Any] | None = None) -> list[LinkInfo]:
    candidates: list[str] = []
    for url in _entity_links(entities):
        candidates.append(url)
    normalized = _normalize_obfuscated(text)
    candidates.extend(match.group(1) for match in URL_RE.finditer(normalized))

    seen: set[str] = set()
    infos: list[LinkInfo] = []
    for raw in candidates:
        url = raw.strip().strip(".,;:!?)]}\"'»").rstrip("/")
        if not url or url in seen:
            continue
        seen.add(url)
        parsed = urlparse(url if "://" in url else f"http://{url}")
        host = (parsed.hostname or "").lower().strip(".")
        if not host:
            continue
        if host.startswith("www."):
            host = host[4:]
        invite = is_invite_url(url, host, parsed.path)
        infos.append(
            LinkInfo(
                url=url,
                domain=host,
                is_invite=invite,
                is_telegram=host in TELEGRAM_HOSTS,
            )
        )
    return infos


def is_invite_url(url: str, host: str | None = None, path: str | None = None) -> bool:
    parsed = urlparse(url if "://" in url else f"http://{url}")
    host = (host or parsed.hostname or "").lower()
    path = path if path is not None else parsed.path
    if url.lower().startswith("tg://join") or "invite=" in url.lower():
        return True
    if host in TELEGRAM_HOSTS:
        cleaned = (path or "").strip("/")
        if cleaned.startswith("+") or cleaned.startswith("joinchat"):
            return True
    return False


def domain_of(url: str) -> str:
    parsed = urlparse(url if "://" in url else f"http://{url}")
    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _matches_domain(host: str, pattern: str) -> bool:
    pattern = pattern.lower().strip().strip(".")
    if pattern.startswith("*."):
        suffix = pattern[2:]
        return host == suffix or host.endswith("." + suffix)
    return host == pattern or host.endswith("." + pattern)


def domain_allowed(host: str, allowlist: Iterable[str]) -> bool:
    return any(_matches_domain(host, pattern) for pattern in allowlist if pattern and pattern.strip())


def find_violations(
    text: str,
    entities: Iterable[Any] | None,
    *,
    allow_domains: Iterable[str] = (),
    block_invites: bool = True,
) -> list[LinkInfo]:
    violations: list[LinkInfo] = []
    for info in extract_link_infos(text, entities):
        if info.is_invite:
            if block_invites:
                violations.append(info)
            continue
        if info.is_telegram:
            # Direct links to users/channels are Telegram-native and not treated as
            # external advertising; invite links are handled above.
            continue
        if domain_allowed(info.domain, allow_domains):
            continue
        violations.append(info)
    return violations


def contains_link(text: str, entities: Iterable[Any] | None = None) -> bool:
    return bool(extract_link_infos(text, entities))
