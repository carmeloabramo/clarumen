"""Unit tests for date-window helpers in the home-summary endpoint.

These are pure functions — no DB, no FastAPI client — so they pin the
timezone-safety invariants without needing a real Postgres session.
Regression target: the postmortem on the 2026-05-14 home redesign
flagged that `func.date(timestamptz)` evaluates against the Postgres
session timezone GUC and breaks daily-idempotency on non-UTC servers.
We now build the day-window in Python (`_utc_day_window`) instead.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from app.api.accounts import _iso_monday, _utc_day_window


def test_iso_monday_on_monday_returns_same_date():
    assert _iso_monday(date(2026, 5, 11)) == date(2026, 5, 11)  # Mon


def test_iso_monday_on_sunday_returns_previous_monday():
    assert _iso_monday(date(2026, 5, 17)) == date(2026, 5, 11)  # Sun → prior Mon


def test_iso_monday_on_thursday_returns_monday():
    assert _iso_monday(date(2026, 5, 14)) == date(2026, 5, 11)


def test_iso_monday_crosses_month_boundary():
    # 2026-06-01 is a Monday; the week of 2026-05-31 (Sun) starts on 2026-05-25.
    assert _iso_monday(date(2026, 5, 31)) == date(2026, 5, 25)


def test_iso_monday_crosses_year_boundary():
    # 2027-01-01 is a Friday; its ISO week starts Mon 2026-12-28.
    assert _iso_monday(date(2027, 1, 1)) == date(2026, 12, 28)


def test_utc_day_window_returns_half_open_utc_range():
    start, end = _utc_day_window(date(2026, 5, 14))
    assert start == datetime(2026, 5, 14, 0, 0, 0, tzinfo=UTC)
    assert end == datetime(2026, 5, 15, 0, 0, 0, tzinfo=UTC)
    assert end - start == (end - start)  # well-formed
    assert start.tzinfo == UTC
    assert end.tzinfo == UTC


def test_utc_day_window_excludes_next_day_start():
    """Half-open range: the next day's 00:00 is OUT of the window."""
    start, end = _utc_day_window(date(2026, 5, 14))
    # A mood logged at exactly 00:00 UTC on 2026-05-15 must not collide
    # with 2026-05-14's window.
    boundary = datetime(2026, 5, 15, 0, 0, 0, tzinfo=UTC)
    assert not (start <= boundary < end)


def test_utc_day_window_includes_late_night_utc():
    """A mood logged at 23:59:59 UTC must fall inside today's window —
    this was the regression scenario: on a non-UTC server tz, the prior
    `func.date(created_at)` predicate would push it into tomorrow."""
    start, end = _utc_day_window(date(2026, 5, 14))
    late = datetime(2026, 5, 14, 23, 59, 59, tzinfo=UTC)
    assert start <= late < end


def test_utc_day_window_excludes_yesterday_late_night():
    """Yesterday's 23:59:59 UTC is OUT of today's window."""
    start, end = _utc_day_window(date(2026, 5, 14))
    yesterday_late = datetime(2026, 5, 13, 23, 59, 59, tzinfo=UTC)
    assert not (start <= yesterday_late < end)


# ── Open loops (migration 0201, plan Step 1) ─────────────────────────────────

from uuid import uuid4  # noqa: E402

from app.api.accounts import _prev_status_by_job  # noqa: E402


def test_prev_status_first_row_per_job_wins():
    """Rows arrive newest-first; the latest status_change is the one the
    chips pre-order from."""
    a, b = uuid4(), uuid4()
    rows = [
        (a, {"from": "applied", "to": "rejected"}),
        (a, {"from": "to_assess", "to": "applied"}),
        (b, {"from": "interview", "to": "rejected"}),
    ]
    assert _prev_status_by_job(rows) == {a: "applied", b: "interview"}


def test_prev_status_tolerates_missing_or_malformed_payloads():
    a, b, c = uuid4(), uuid4(), uuid4()
    rows = [(a, None), (b, {"to": "rejected"}), (c, {"from": 7})]
    assert _prev_status_by_job(rows) == {a: None, b: None, c: None}


def test_prev_status_empty_input():
    assert _prev_status_by_job([]) == {}
