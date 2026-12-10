from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta

from tgbot.utils.time import as_naive_utc, get_zone, now_utc

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def parse_time_local(value: str) -> time:
    match = _TIME_RE.match((value or "").strip())
    if not match:
        raise ValueError("Время должно быть в формате HH:MM")
    return time(int(match.group(1)), int(match.group(2)))


def next_daily_run(time_local: str, tz_name: str, *, base: datetime | None = None) -> datetime:
    """Return the next scheduled UTC datetime for a HH:MM local time."""
    base = base or now_utc()
    zone = get_zone(tz_name)
    local_now = base.replace(tzinfo=UTC).astimezone(zone)
    target_time = parse_time_local(time_local)
    scheduled = datetime.combine(local_now.date(), target_time, tzinfo=zone)
    if scheduled <= local_now:
        scheduled += timedelta(days=1)
    return as_naive_utc(scheduled)


def today_run(time_local: str, tz_name: str, *, base: datetime | None = None) -> datetime:
    """Return today's scheduled UTC datetime, even if it is already in the past."""
    base = base or now_utc()
    zone = get_zone(tz_name)
    local_now = base.replace(tzinfo=UTC).astimezone(zone)
    scheduled = datetime.combine(local_now.date(), parse_time_local(time_local), tzinfo=zone)
    return as_naive_utc(scheduled)


def local_date_label(value: datetime, tz_name: str) -> str:
    return value.replace(tzinfo=UTC).astimezone(get_zone(tz_name)).strftime("%Y-%m-%d")


def is_due(
    *,
    time_local: str,
    tz_name: str,
    last_run_local_date: str | None,
    catch_up_minutes: int,
    base: datetime | None = None,
) -> tuple[bool, datetime]:
    """Return whether today's post is due and the scheduled UTC time.

    A post is due from its scheduled time until catch-up expires. Outside that
    window the next run is tomorrow.
    """
    base = base or now_utc()
    scheduled = today_run(time_local, tz_name, base=base)
    local_today = local_date_label(base, tz_name)
    if last_run_local_date == local_today:
        return False, next_daily_run(time_local, tz_name, base=base)
    if base < scheduled:
        return False, scheduled
    if base - scheduled <= timedelta(minutes=max(0, catch_up_minutes)):
        return True, scheduled
    return False, next_daily_run(time_local, tz_name, base=base)
