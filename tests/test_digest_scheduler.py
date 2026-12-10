from __future__ import annotations

from datetime import datetime

import pytest

from tgbot.services.digests.scheduler import (
    is_due,
    next_daily_run,
    parse_time_local,
    today_run,
)


def test_parse_time_local_rejects_bad_values():
    assert parse_time_local("07:00").hour == 7
    with pytest.raises(ValueError):
        parse_time_local("7:00")


def test_next_daily_run_uses_moscow_time():
    base = datetime(2026, 12, 10, 3, 0)  # 06:00 MSK
    nxt = next_daily_run("07:00", "Europe/Moscow", base=base)
    assert nxt == datetime(2026, 12, 10, 4, 0)


def test_next_daily_run_moves_to_tomorrow_after_time():
    base = datetime(2026, 12, 10, 5, 0)  # 08:00 MSK
    nxt = next_daily_run("07:00", "Europe/Moscow", base=base)
    assert nxt == datetime(2026, 12, 11, 4, 0)


def test_is_due_catch_up_and_dedupe():
    scheduled = today_run("07:00", "Europe/Moscow", base=datetime(2026, 12, 10, 4, 0))
    due, target = is_due(
        time_local="07:00",
        tz_name="Europe/Moscow",
        last_run_local_date=None,
        catch_up_minutes=120,
        base=datetime(2026, 12, 10, 4, 5),
    )
    assert due is True
    assert target == scheduled

    due, target = is_due(
        time_local="07:00",
        tz_name="Europe/Moscow",
        last_run_local_date="2026-12-10",
        catch_up_minutes=120,
        base=datetime(2026, 12, 10, 4, 5),
    )
    assert due is False
    assert target == datetime(2026, 12, 11, 4, 0)

    due, target = is_due(
        time_local="07:00",
        tz_name="Europe/Moscow",
        last_run_local_date=None,
        catch_up_minutes=30,
        base=datetime(2026, 12, 10, 6, 0),
    )
    assert due is False
    assert target == datetime(2026, 12, 11, 4, 0)


def test_is_due_before_time():
    due, target = is_due(
        time_local="19:00",
        tz_name="Europe/Moscow",
        last_run_local_date=None,
        catch_up_minutes=120,
        base=datetime(2026, 12, 10, 10, 0),
    )
    assert due is False
    assert target == datetime(2026, 12, 10, 16, 0)
