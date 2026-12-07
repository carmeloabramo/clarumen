"""Unit tests for the atomic quota helpers (Bucket B B10).

Two surfaces:

1. Pure-function tests for ``_advance_one_calendar_month`` (calendar math:
   month rollover, year rollover, day-overflow snap-to-last-day, leap year).

2. Integration tests for the three write helpers (``_maybe_reset_monthly_quota``,
   ``_atomic_increment_counter``, ``reserve_quota``) via a stub-Session DB
   seam. No psycopg2 dependency. Same primitive shape as
   ``test_spend_anomaly.py`` — verifies the SQL is dispatched with the right
   parameter binds, the row-count path is taken correctly, and concurrency
   guards no-op rather than crash.

Read-side helpers (``is_free``, ``monthly_quota``, ``cv_uploads_remaining``,
``should_reset_quota``) are deliberately not re-tested here — they're pure
attribute reads on the Account model and any breakage shows up in the
``/auth/me`` integration the moment a frontend build runs.
"""
from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services.quotas import (
    _FREE_LIMITS,
    QuotaExceeded,
    _advance_one_calendar_month,
    _atomic_increment_counter,
    _maybe_reset_monthly_quota,
    reserve_quota,
)

# ── _advance_one_calendar_month — pure calendar math ──────────────────


def _acct(plan_tier: str, *, exempt: bool = False):
    """Minimal Account for reserve_quota, which now takes the row rather than a
    tier string — the change that closed the billing_exempt bypass."""
    from app.models.account import Account

    a = Account(email="q@example.com", plan_tier=plan_tier)
    a.billing_exempt = exempt
    return a

def test_advance_simple_mid_month() -> None:
    """Middle-of-month date advances cleanly to the same day next month."""
    src = datetime(2026, 5, 15, 12, 30, 45, tzinfo=UTC)
    assert _advance_one_calendar_month(src) == datetime(
        2026, 6, 15, 12, 30, 45, tzinfo=UTC
    )


def test_advance_year_rollover_from_december() -> None:
    """December rolls into January of the next year — month=1, year+1."""
    src = datetime(2026, 12, 10, 9, 0, 0, tzinfo=UTC)
    assert _advance_one_calendar_month(src) == datetime(
        2027, 1, 10, 9, 0, 0, tzinfo=UTC
    )


def test_advance_day_overflow_jan31_to_feb28() -> None:
    """Jan 31 + 1 month → Feb 28 in a non-leap year (snap to last valid day)."""
    src = datetime(2026, 1, 31, 0, 0, 0, tzinfo=UTC)
    # 2026 is not a leap year; February has 28 days.
    assert _advance_one_calendar_month(src) == datetime(
        2026, 2, 28, 0, 0, 0, tzinfo=UTC
    )


def test_advance_day_overflow_jan31_to_feb29_leap_year() -> None:
    """Jan 31 + 1 month → Feb 29 in a leap year."""
    src = datetime(2028, 1, 31, 0, 0, 0, tzinfo=UTC)
    # 2028 is a leap year.
    assert _advance_one_calendar_month(src) == datetime(
        2028, 2, 29, 0, 0, 0, tzinfo=UTC
    )


def test_advance_day_overflow_mar31_to_apr30() -> None:
    """Mar 31 + 1 month → Apr 30 (April only has 30 days)."""
    src = datetime(2026, 3, 31, 14, 0, 0, tzinfo=UTC)
    assert _advance_one_calendar_month(src) == datetime(
        2026, 4, 30, 14, 0, 0, tzinfo=UTC
    )


# ── Stub Session: returns canned `.first()` tuples in queue order ─────


def _make_db_stub(result_queue: list[object]) -> MagicMock:
    """Build a MagicMock Session whose execute() returns canned results in
    queue order. Each .execute() call dequeues one entry and returns a
    SimpleNamespace whose .first() returns it (or None).

    Tuple-shaped entries simulate UPDATE ... RETURNING rows; ``None`` entries
    simulate WHERE-clause no-match. Each call also records the SQL string +
    bound parameters on ``db.execute.call_args_list`` so tests can assert
    what was dispatched.
    """
    q = deque(result_queue)

    def _execute(*_args, **_kwargs):
        value = q.popleft() if q else None
        return SimpleNamespace(first=lambda: value)

    db = MagicMock()
    db.execute.side_effect = _execute
    return db


# ── _maybe_reset_monthly_quota — concurrency-guard semantics ──────────


def test_reset_returns_new_watermark_when_match() -> None:
    """Watermark in the past → UPDATE matches → RETURNING gives next window."""
    aid = uuid4()
    now = datetime(2026, 5, 27, 10, 0, 0, tzinfo=UTC)
    expected_next = datetime(2026, 6, 27, 10, 0, 0, tzinfo=UTC)
    db = _make_db_stub([(expected_next,)])

    result = _maybe_reset_monthly_quota(db, aid, now=now)

    assert result == expected_next
    db.execute.assert_called_once()
    # Verify the bound parameters include the computed next window.
    bound = db.execute.call_args.args[1]
    assert bound["aid"] == aid
    assert bound["now"] == now
    assert bound["next_window"] == expected_next


def test_reset_returns_none_when_already_reset_by_another_request() -> None:
    """WHERE clause didn't match → result.first() is None → no-op return.

    Models the concurrency guard: two simultaneous reservations both see an
    expired watermark; the first UPDATE matches and resets, the second's
    UPDATE matches zero rows because the watermark has already advanced.
    The second call must not crash and must not retry the reset.
    """
    db = _make_db_stub([None])
    result = _maybe_reset_monthly_quota(db, uuid4())
    assert result is None
    db.execute.assert_called_once()


def test_reset_uses_now_default_when_omitted() -> None:
    """When ``now`` is not passed the helper substitutes ``datetime.now(utc)``;
    verifies the bind dict still carries a tz-aware datetime."""
    db = _make_db_stub([(datetime(2099, 1, 1, tzinfo=UTC),)])
    _maybe_reset_monthly_quota(db, uuid4())
    bound = db.execute.call_args.args[1]
    assert bound["now"].tzinfo is not None


# ── _atomic_increment_counter — guard fires or doesn't ────────────────


def test_increment_under_limit_returns_new_value() -> None:
    """RETURNING gives new counter value when the WHERE limit guard holds."""
    db = _make_db_stub([(5,)])
    new_value = _atomic_increment_counter(db, uuid4(), "jobs", limit=10)
    assert new_value == 5


def test_increment_at_limit_raises_quota_exceeded() -> None:
    """UPDATE matches zero rows → follow-up SELECT reports the current value
    → QuotaExceeded raised with that value echoed back."""
    aid = uuid4()
    # 1st execute: UPDATE returns no row (guard fired).
    # 2nd execute: SELECT returns the current counter for the message.
    db = _make_db_stub([None, (10,)])

    with pytest.raises(QuotaExceeded) as exc_info:
        _atomic_increment_counter(db, aid, "jobs", limit=10)

    assert exc_info.value.kind == "jobs"
    assert exc_info.value.used == 10
    assert exc_info.value.limit == 10
    # Both queries fired: the UPDATE attempt + the follow-up SELECT.
    assert db.execute.call_count == 2


def test_increment_unconditional_when_limit_none() -> None:
    """Paid-tier path: limit=None → no WHERE-clause guard, UPDATE always
    succeeds (no follow-up SELECT), counter advances unconditionally."""
    db = _make_db_stub([(57,)])
    new_value = _atomic_increment_counter(db, uuid4(), "coach_sessions", limit=None)
    assert new_value == 57
    # No fallback SELECT for paid tier — exactly one round-trip.
    assert db.execute.call_count == 1


def test_increment_uses_column_for_kind() -> None:
    """Each QuotaKind hits its own column name in the rendered SQL.
    Catches a regression where the dispatch table dropped or swapped a kind."""
    cases = {
        "jobs": "lifetime_jobs_added",
        "apps": "lifetime_apps_used",
        "coach_sessions": "lifetime_coach_sessions",
        "cv_uploads": "lifetime_cv_uploads",
        "coach_turns": "lifetime_coach_turns",
        "mock_interviews": "lifetime_mock_interviews",
    }
    for kind, expected_column in cases.items():
        db = _make_db_stub([(1,)])
        _atomic_increment_counter(db, uuid4(), kind, limit=None)  # type: ignore[arg-type]
        rendered_sql = str(db.execute.call_args.args[0])
        assert expected_column in rendered_sql, f"{kind} did not render {expected_column}"


# ── reserve_quota — composite: reset, then increment ──────────────────


def test_reserve_quota_free_tier_happy_path() -> None:
    """Free tier under the limit: reset runs (or no-ops), increment succeeds."""
    # ONE execute since 0197 — free allowances are lifetime, so reserve_quota
    # no longer resets a window before incrementing.
    db = _make_db_stub([(1,)])
    new_value = reserve_quota(db, uuid4(), "cv_uploads", account=_acct("free"))
    assert new_value == 1
    assert db.execute.call_count == 1


def test_reserve_quota_free_tier_at_limit_raises() -> None:
    """Free tier hitting the limit: reset no-ops (already reset this window),
    increment guard trips, QuotaExceeded surfaces from the helper to the
    caller — no silent success."""
    db = _make_db_stub([
        None,                            # increment guard fired
        (_FREE_LIMITS["cv_uploads"],),   # SELECT for the message
    ])
    with pytest.raises(QuotaExceeded):
        reserve_quota(db, uuid4(), "cv_uploads", account=_acct("free"))


def test_reserve_quota_paid_tier_skips_limit_guard() -> None:
    """Paid tier: limit is None, increment is unconditional. Even at
    counter=999 the call succeeds — the WHERE clause has no guard."""
    db = _make_db_stub([(1000,)])  # unconditional increment, no reset
    new_value = reserve_quota(db, uuid4(), "jobs", account=_acct("pro_monthly"))
    assert new_value == 1000


def test_reserve_quota_pro_annual_also_skips_guard() -> None:
    """Both paid tiers (pro_monthly + pro_annual) take the unconditional
    path. Guards the "is_free uses != 'free' not plan_tier=='pro_monthly'"
    invariant — adding a new paid tier later must not silently re-gate it."""
    db = _make_db_stub([(42,)])
    new_value = reserve_quota(db, uuid4(), "apps", account=_acct("pro_annual"))
    assert new_value == 42


def test_reserve_quota_never_resets_the_window() -> None:
    """The inverse of the test this replaces, and the load-bearing property of
    the lifetime model (0197).

    Free allowances used to renew every calendar month, so a non-converting free
    user cost $2.93-4.47 EVERY month indefinitely. They are now granted once. If
    a reset ever creeps back in, the counters silently start renewing again and
    the cost model quietly reverts — with nothing failing and nobody noticing
    until the bill does it for them.

    Asserted as "exactly one statement executes", because that is the shape a
    reintroduced reset would break.
    """
    db = _make_db_stub([(1,)])
    reserve_quota(db, uuid4(), "jobs", account=_acct("free"))
    assert db.execute.call_count == 1, "a second statement means the window is resetting again"


def test_reserve_quota_still_accepts_now_for_callers_that_pass_it() -> None:
    """`now` is vestigial after 0197 but kept in the signature so existing
    callers do not break. It must be inert, not an error."""
    frozen = datetime(2026, 5, 27, 13, 0, 0, tzinfo=UTC)
    db = _make_db_stub([(1,)])
    assert reserve_quota(db, uuid4(), "jobs", account=_acct("free"), now=frozen) == 1


# ── admin overrides reach the guard ───────────────────────────────────


@pytest.mark.parametrize("kind", sorted(_FREE_LIMITS))
def test_reserve_quota_uses_the_admin_override(kind: str) -> None:
    """An Admin -> Settings override (platform_config.free_limits) is the limit
    the UPDATE guard binds, for every kind, including mock_interviews, which
    was a hard-coded constant before it became a quota kind."""
    db = _make_db_stub([(1,)])
    db.get.return_value = SimpleNamespace(free_limits={kind: 7})
    reserve_quota(db, uuid4(), kind, account=_acct("free"))  # type: ignore[arg-type]
    assert db.execute.call_args.args[1]["limit"] == 7


def test_reserve_quota_mock_interviews_default_is_one() -> None:
    """Without an override the mock-interview allowance stays at its old value."""
    db = _make_db_stub([(1,)])
    db.get.return_value = SimpleNamespace(free_limits=None)
    reserve_quota(db, uuid4(), "mock_interviews", account=_acct("free"))
    assert db.execute.call_args.args[1]["limit"] == 1 == _FREE_LIMITS["mock_interviews"]
