from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter

UTC = UTC

_DURATION_RE = re.compile(r"(?i)^\s*(\d+)\s*(s|sec|m|min|h|hour|d|day|w|week|мес|м|ч|д|н|мин|сек)?\s*$")
_DURATION_WORDS = {
    "s": 1,
    "sec": 1,
    "сек": 1,
    "m": 60,
    "min": 60,
    "мин": 60,
    "м": 60,
    "h": 3600,
    "hour": 3600,
    "ч": 3600,
    "d": 86400,
    "day": 86400,
    "д": 86400,
    "w": 604800,
    "week": 604800,
    "н": 604800,
}


def now_utc() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def as_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def as_aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def get_zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def to_tz(value: datetime, tz_name: str | None) -> datetime:
    return as_aware_utc(value).astimezone(get_zone(tz_name))


def local_day(value: datetime, tz_name: str | None) -> date:
    return to_tz(value, tz_name).date()


def day_bounds_utc(day: date, tz_name: str | None) -> tuple[datetime, datetime]:
    zone = get_zone(tz_name)
    start = datetime.combine(day, time.min, tzinfo=zone)
    end = start + timedelta(days=1)
    return as_naive_utc(start), as_naive_utc(end)


def parse_duration(value: str | int | None) -> timedelta | None:
    """Parse '10m', '2h', '7d', '30' (minutes by default) or 'permanent'."""
    if value is None:
        return None
    if isinstance(value, int):
        return timedelta(minutes=value) if value > 0 else None
    text = value.strip().lower()
    if not text:
        return None
    if text in {"permanent", "forever", "навсегда", "бессрочно", "0"}:
        return None
    match = _DURATION_RE.match(text)
    if not match:
        return None
    amount = int(match.group(1))
    unit = (match.group(2) or "m").lower()
    return timedelta(seconds=amount * _DURATION_WORDS.get(unit, 60))


def format_duration(value: timedelta | int | None) -> str:
    if value is None:
        return "навсегда"
    seconds = int(value.total_seconds()) if isinstance(value, timedelta) else int(value)
    if seconds <= 0:
        return "навсегда"
    parts: list[str] = []
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if days:
        parts.append(f"{days} д")
    if hours:
        parts.append(f"{hours} ч")
    if minutes:
        parts.append(f"{minutes} мин")
    if seconds and not parts:
        parts.append(f"{seconds} с")
    return " ".join(parts)


def human_datetime(value: datetime | None, tz_name: str | None = "Europe/Moscow") -> str:
    if value is None:
        return "—"
    local = to_tz(value, tz_name)
    return local.strftime("%d.%m.%Y %H:%M")


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return as_aware_utc(value).isoformat()


def next_cron_run(expr: str, tz_name: str, base: datetime | None = None) -> datetime:
    zone = get_zone(tz_name)
    start = (base or now_utc()).replace(tzinfo=UTC).astimezone(zone)
    iterator = croniter(expr, start)
    nxt = iterator.get_next(datetime)
    if nxt.tzinfo is None:
        nxt = nxt.replace(tzinfo=zone)
    return as_naive_utc(nxt)


def cron_preview(expr: str, tz_name: str, count: int = 5) -> list[datetime]:
    zone = get_zone(tz_name)
    start = now_utc().replace(tzinfo=UTC).astimezone(zone)
    iterator = croniter(expr, start)
    result: list[datetime] = []
    for _ in range(count):
        nxt = iterator.get_next(datetime)
        if nxt.tzinfo is None:
            nxt = nxt.replace(tzinfo=zone)
        result.append(as_naive_utc(nxt))
    return result


def humanize_ago(value: datetime | None, locale: str = "ru") -> str:
    if value is None:
        return "никогда"
    seconds = max(0, int((now_utc() - as_naive_utc(value)).total_seconds()))
    if seconds < 60:
        return "только что"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} мин назад"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} ч назад"
    days, hours = divmod(hours, 24)
    if days < 30:
        return f"{days} дн назад"
    return human_datetime(value)


def utc_day(value: date) -> date:
    return value
