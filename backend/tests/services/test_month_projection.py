"""Month-end spend projection (services/ops_snapshot.py), at the boundaries the
#217 review flagged: day 1, month end, December rollover, February."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.services.ops_snapshot import RATE_WINDOW_DAYS, month_bounds, project_month


def _at(y: int, m: int, d: int, h: int = 0, mi: int = 0) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=UTC)


@pytest.mark.parametrize(
    ("now", "start", "nxt"),
    [
        (_at(2026, 12, 7, 9), _at(2026, 12, 1), _at(2027, 1, 1)),  # December rolls the year
        (_at(2027, 2, 14), _at(2027, 2, 1), _at(2027, 3, 1)),
        (_at(2028, 2, 29, 23, 59), _at(2028, 2, 1), _at(2028, 3, 1)),  # leap day
        (_at(2027, 1, 31, 23, 59), _at(2027, 1, 1), _at(2027, 2, 1)),
    ],
)
def test_month_bounds(now: datetime, start: datetime, nxt: datetime) -> None:
    assert month_bounds(now) == (start, nxt)


def test_day_one_uses_last_weeks_rate_not_one_hour() -> None:
    # 03:05 on the 1st: the month holds 20 cents, the trailing week $70 ($10/day).
    now = _at(2027, 1, 1, 3, 5)
    projected = project_month(20, 7000, now)
    remaining = (month_bounds(now)[1] - now).total_seconds() / 86400
    assert projected == round(20 + 1000 * remaining)
    assert 30_000 < projected < 31_000  # about a month at $10/day, not $0.20 x 31


def test_one_early_spike_is_diluted_across_the_week() -> None:
    # Day 2: a single $50 spike is the whole month so far and the whole week.
    now = _at(2027, 3, 2, 3)
    old_way = int(5000 * 31 / max(1 + 3 / 24, 1.0))  # mtd x days / elapsed
    new_way = project_month(5000, 5000, now)
    assert new_way < old_way / 4


def test_month_end_projection_equals_spend_so_far() -> None:
    now = _at(2027, 1, 31, 23, 59)
    assert project_month(12_345, 7000, now) - 12_345 <= 1  # one minute left


def test_february_has_fewer_days_left() -> None:
    feb = project_month(0, RATE_WINDOW_DAYS * 100, _at(2027, 2, 1))  # $1/day, 28 days
    leap = project_month(0, RATE_WINDOW_DAYS * 100, _at(2028, 2, 1))  # 29 days
    assert (feb, leap) == (2800, 2900)


def test_never_below_spend_so_far() -> None:
    assert project_month(900, 0, _at(2027, 5, 10)) == 900
