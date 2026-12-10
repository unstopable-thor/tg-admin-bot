from datetime import datetime

from tgbot.db.models import ScheduledPost
from tgbot.services.posts import compute_next_run, schedule_post


def make_post(kind, run_at, run_dates=None):
    return ScheduledPost(
        schedule_kind=kind,
        run_at=run_at,
        run_dates=run_dates or [],
        timezone="Europe/Moscow",
    )


def test_daily_next_run_keeps_moscow_time():
    post = make_post("daily", datetime(2026, 12, 10, 6, 0))  # 09:00 MSK
    assert compute_next_run(post, base=datetime(2026, 12, 10, 7, 0)) == datetime(2026, 12, 11, 6, 0)


def test_weekly_next_run_uses_anchor_weekday():
    post = make_post("weekly", datetime(2026, 12, 7, 6, 0))  # Monday 09:00 MSK
    assert compute_next_run(post, base=datetime(2026, 12, 10, 7, 0)) == datetime(2026, 12, 14, 6, 0)


def test_monthly_next_run_keeps_end_of_month():
    post = make_post("monthly", datetime(2026, 1, 31, 7, 0))  # 10:00 MSK
    assert compute_next_run(post, base=datetime(2026, 2, 1, 7, 0)) == datetime(2026, 2, 28, 7, 0)


def test_selected_dates_pick_next_date():
    post = make_post(
        "dates",
        None,
        ["2026-12-10T07:00:00+00:00", "2026-12-15T07:00:00+00:00", "2026-12-20T07:00:00+00:00"],
    )
    assert compute_next_run(post, base=datetime(2026, 12, 11, 0, 0)) == datetime(2026, 12, 15, 7, 0)


def test_schedule_post_sets_draft_when_dates_are_past():
    post = make_post("dates", None, ["2026-12-01T07:00:00"])
    schedule_post(post, base=datetime(2026, 12, 10, 0, 0))
    assert post.next_run_at is None
    assert post.status == "draft"
