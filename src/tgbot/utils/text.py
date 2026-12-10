from __future__ import annotations

import html
import re
import unicodedata

import bleach

ALLOWED_TAGS = [
    "a",
    "b",
    "strong",
    "i",
    "em",
    "u",
    "ins",
    "s",
    "strike",
    "del",
    "code",
    "pre",
    "blockquote",
    "tg-spoiler",
    "tg-emoji",
    "span",
    "br",
]

ALLOWED_ATTRIBUTES = {
    "a": ["href", "title"],
    "code": ["class"],
    "pre": ["class"],
    "blockquote": ["expandable"],
    "tg-emoji": ["emoji-id"],
    "span": ["class"],
}

ALLOWED_PROTOCOLS = ["http", "https", "tg", "mailto"]

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_TAG_RE = re.compile(r"<[^>]+>")
_MENTION_RE = re.compile(r"@[A-Za-z0-9_]{4,32}")

HOMOGLYPHS = str.maketrans(
    {
        "а": "a",
        "в": "b",
        "е": "e",
        "ё": "e",
        "к": "k",
        "м": "m",
        "н": "h",
        "о": "o",
        "р": "p",
        "с": "c",
        "т": "t",
        "у": "y",
        "х": "x",
        "і": "i",
        "ї": "i",
        "ј": "j",
        "ѕ": "s",
        "ԁ": "d",
        "ӏ": "l",
        "ɑ": "a",
        "ɡ": "g",
    }
)


def escape_html(value: str | None) -> str:
    return html.escape(value or "", quote=False)


def sanitize_telegram_html(value: str) -> str:
    cleaned = bleach.clean(
        value or "",
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols=ALLOWED_PROTOCOLS,
        strip=True,
        strip_comments=True,
    )
    return cleaned.strip()


def strip_html(value: str) -> str:
    return html.unescape(_TAG_RE.sub("", value or "")).strip()


def truncate(value: str, limit: int = 4096, suffix: str = "…") -> str:
    if len(value) <= limit:
        return value
    return value[: max(0, limit - len(suffix))] + suffix


def split_plain_text(value: str, limit: int = 4000) -> list[str]:
    """Split plain text into <= limit chunks without breaking words where possible."""
    text = value.strip()
    if not text:
        return []
    chunks: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunk = text[:cut].strip()
        if chunk:
            chunks.append(chunk)
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks


def normalize_for_match(value: str) -> str:
    text = unicodedata.normalize("NFKC", value or "").lower()
    text = _ZERO_WIDTH_RE.sub("", text)
    text = text.translate(HOMOGLYPHS)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def contains_stopword(text: str, stopwords: list[str]) -> str | None:
    normalized = normalize_for_match(text)
    if not normalized:
        return None
    for raw in stopwords:
        word = (raw or "").strip()
        if not word:
            continue
        if word.lower().startswith("re:"):
            pattern = word[3:].strip()
            try:
                if re.search(pattern, text, flags=re.IGNORECASE | re.UNICODE):
                    return word
            except re.error:
                continue
        else:
            needle = normalize_for_match(word)
            if needle and needle in normalized:
                return word
    return None


def extract_mentions(text: str) -> list[str]:
    return _MENTION_RE.findall(text or "")


def pluralize_ru(number: int, one: str, few: str, many: str) -> str:
    mod10 = number % 10
    mod100 = number % 100
    if mod10 == 1 and mod100 != 11:
        return one
    if 2 <= mod10 <= 4 and not 12 <= mod100 <= 14:
        return few
    return many


def bytes_to_human(value: int) -> str:
    size = float(value)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if size < 1024 or unit == "ГБ":
            return f"{size:.0f} {unit}" if unit == "Б" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} ГБ"
