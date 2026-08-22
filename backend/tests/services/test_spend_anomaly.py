"""Unit tests for the per-account spend-anomaly detector (Bucket B B8).

Two test surfaces:

1. ``_should_flag`` — pure trip-logic function. Tested directly with
   spend integers + cap; no DB, no fixtures. Covers ratio path, cap-50pct
   path, both-fire ordering, zero-history guard, division-by-zero guard.

2. ``check_and_flag`` — the integration entry point. Tested with a
   minimal stub Session whose ``execute()`` returns canned scalars in a
   queue; verifies debounce short-circuits BEFORE the SUM queries fire,
   verifies the AuthEvent row gets the right ``event_type`` + meta on a
   real trip, verifies the exception path swallows + rolls back without
   propagating.

Same primitive as ``test_output_filter.py`` and ``test_injection_filter.py``
— pure-function emphasis, stub the DB at the seam rather than spinning
up a Postgres fixture. No psycopg2 dependency.
"""
from __future__ import annotations

from collections import deque
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.services.spend_anomaly import (
    EVENT_TYPE,
    _should_flag,
    check_and_flag,
)

# ── _should_flag — pure trip logic ────────────────────────────────────


def test_should_flag_returns_none_on_zero_history() -> None:
    """First-ever LLM call: s_24h == s_1h, no prior-23h baseline.
    Ratio path must short-circuit; cap path can still fire if relevant.
    Here the spend is well below any cap so → None."""
    assert _should_flag(50, 50, 1000) is None


def test_should_flag_returns_ratio_on_3x_burst() -> None:
    """Prior 23h averaged ~10 c/h (230 cents); current hour spends 100 c
    (10× the average). Trips ratio."""
    assert _should_flag(s_1h_cents=100, s_24h_cents=330, daily_cap_cents=10_000) == "ratio"


def test_should_flag_returns_none_on_within_ratio_burst() -> None:
    """Prior 23h averaged ~10 c/h (230 cents); current hour spends 25 c
    (~2.5× average). Below the 3× threshold → no trip."""
    assert _should_flag(s_1h_cents=25, s_24h_cents=255, daily_cap_cents=10_000) is None


def test_should_flag_returns_cap_50pct_on_slow_burn() -> None:
    """No ratio burst (spend is even across the 24h window) but the 24h
    total is over 50% of the daily cap. Cap path trips."""
    # 240/h × 24h = 5760 cents spent; cap = 10_000; 50% threshold = 5000.
    # 5760 > 5000 → cap_50pct fires. Ratio doesn't because 1h is right
    # at the average so the 3× multiplier comfortably contains it.
    assert _should_flag(s_1h_cents=240, s_24h_cents=5760, daily_cap_cents=10_000) == "cap_50pct"


def test_should_flag_returns_ratio_when_both_would_fire() -> None:
    """When both conditions would trip, ratio wins (the more diagnostic
    label). Ratio is evaluated first by design."""
    # 1h = 4000 (huge burst), 24h = 6000, cap = 10_000 (50% = 5000).
    # Ratio: prior_23h = 2000 → avg ~87/h → 3× ≈ 261 → 4000 >> threshold.
    # Cap: 6000 > 5000 → both trip. Ratio wins.
    assert _should_flag(s_1h_cents=4000, s_24h_cents=6000, daily_cap_cents=10_000) == "ratio"


def test_should_flag_handles_zero_cap_no_crash() -> None:
    """If the cap is 0 (not configured), the cap-path must be inactive,
    not a divide-by-zero — just no-trip on that branch.
    Inputs chosen to also stay under the ratio threshold: prior_23h_avg
    is 100/23 ≈ 4.3 c/h; 3× is ≈ 13 c. 1h spend of 10 c is below 13."""
    assert _should_flag(s_1h_cents=10, s_24h_cents=110, daily_cap_cents=0) is None


def test_should_flag_exact_threshold_does_not_trip() -> None:
    """Ratio at exactly 3× → must NOT trip (strict >). Same for cap at
    exactly 50% (strict >)."""
    # Prior 23h = 230, avg = 10/h, 3× threshold = 30. 1h = 30 → not > 30 → no trip.
    # 24h = 260, cap = 520, 50% threshold = 260 → not > 260 → no trip.
    assert _should_flag(s_1h_cents=30, s_24h_cents=260, daily_cap_cents=520) is None


def test_should_flag_negative_prior_safety() -> None:
    """Pathological input where s_1h > s_24h (shouldn't happen in
    practice — the 24h window is a superset of 1h — but the function
    must not crash). prior_23h goes negative; the > 0 guard skips ratio."""
    assert _should_flag(s_1h_cents=100, s_24h_cents=50, daily_cap_cents=0) is None


# ── check_and_flag — integration with stub session ────────────────────


def _make_db_stub(scalar_queue: list[object]) -> MagicMock:
    """Build a MagicMock Session whose execute() returns canned scalar values
    in queue order. Each .execute() call dequeues one result; the result
    is a SimpleNamespace exposing scalar_one_or_none() and scalar_one()
    that both return the dequeued value.
    """
    q = deque(scalar_queue)

    def _execute(*_args, **_kwargs):
        value = q.popleft()
        return SimpleNamespace(
            scalar_one_or_none=lambda: value,
            scalar_one=lambda: value,
        )

    db = MagicMock()
    db.execute.side_effect = _execute
    db.add = MagicMock()
    db.commit = MagicMock()
    db.rollback = MagicMock()
    return db


def test_check_and_flag_short_circuits_when_recently_flagged(monkeypatch) -> None:
    """First DB call is the debounce SELECT; if it returns a row id (not
    None), no SUM queries fire and no AuthEvent is written."""
    db = _make_db_stub([uuid4()])  # debounce returns a uuid → recent flag
    monkeypatch.setattr(
        "app.services.budget._load_config",
        lambda _: (0, 10_000),
    )

    check_and_flag(db, account_id=uuid4(), request_id="req-1")

    assert db.execute.call_count == 1, "only the debounce query should run"
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_check_and_flag_emits_auth_event_on_ratio_trip(monkeypatch) -> None:
    """Debounce clean → SUM queries fire → trip → db.add(AuthEvent(...))
    + commit. Verifies the AuthEvent constructor args carry the right
    event_type, request_id, and meta payload."""
    aid = uuid4()
    # Stub queue:
    #   1) debounce SELECT → None  (no recent flag)
    #   2) s_1h SUM         → 4000  (huge 1h spend)
    #   3) s_24h SUM        → 6000  (prior 23h avg = 87 c/h)
    db = _make_db_stub([None, 4000, 6000])
    monkeypatch.setattr(
        "app.services.budget._load_config",
        lambda _: (0, 10_000),  # account_cap = 10_000 cents
    )

    check_and_flag(db, account_id=aid, request_id="req-burst")

    db.add.assert_called_once()
    db.commit.assert_called_once()
    # Inspect the AuthEvent that got added.
    added = db.add.call_args.args[0]
    assert added.event_type == EVENT_TYPE
    assert added.account_id == aid
    assert added.request_id == "req-burst"
    assert added.meta == {
        "trip_reason": "ratio",
        "s_1h_cents": 4000,
        "s_24h_cents": 6000,
        "daily_cap_cents": 10_000,
    }


def test_check_and_flag_emits_auth_event_on_cap_trip(monkeypatch) -> None:
    """Even-spend pattern that doesn't burst on ratio but crosses the
    50%-of-cap threshold trips with reason='cap_50pct'."""
    db = _make_db_stub([None, 240, 5760])
    monkeypatch.setattr(
        "app.services.budget._load_config",
        lambda _: (0, 10_000),
    )

    check_and_flag(db, account_id=uuid4(), request_id="req-slow")

    db.add.assert_called_once()
    added = db.add.call_args.args[0]
    assert added.meta["trip_reason"] == "cap_50pct"


def test_check_and_flag_no_emit_when_under_thresholds(monkeypatch) -> None:
    """Spend is real but below both thresholds — no AuthEvent row."""
    db = _make_db_stub([None, 25, 255])  # within 2.5× ratio, under cap
    monkeypatch.setattr(
        "app.services.budget._load_config",
        lambda _: (0, 10_000),
    )

    check_and_flag(db, account_id=uuid4(), request_id=None)

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_check_and_flag_swallows_exceptions(monkeypatch) -> None:
    """If db.execute() raises, the caller's response MUST NOT fail.
    The function logs + rolls back and returns normally."""
    db = MagicMock()
    db.execute.side_effect = RuntimeError("DB connection lost")
    db.rollback = MagicMock()

    # Should not raise.
    check_and_flag(db, account_id=uuid4(), request_id="req-broken")

    db.rollback.assert_called_once()


def test_check_and_flag_swallows_rollback_failure(monkeypatch) -> None:
    """Even if rollback itself fails, the outer caller must not see
    the exception. The inner try/except around rollback handles it."""
    db = MagicMock()
    db.execute.side_effect = RuntimeError("DB connection lost")
    db.rollback.side_effect = RuntimeError("rollback also failed")

    check_and_flag(db, account_id=uuid4(), request_id=None)  # no raise


# ── Ratio noise floor (2026-08-22) ──────────────────────────────────────────
#
# The first real production firing was $0.17 — arithmetically correct, and
# exactly the kind of page people learn to ignore. The floor suppresses that,
# but ONLY when a daily cap exists to catch what falls beneath it.


def test_ratio_floor_suppresses_trivial_burst_when_capped() -> None:
    """The real 2026-08-22 firing, replayed: 17c in the hour against a ~1.3c/h
    baseline. Ratio-true, operationally meaningless — suppressed once a cap
    exists to catch anything sustained below the floor."""
    assert _should_flag(s_1h_cents=17, s_24h_cents=46, daily_cap_cents=10_000) is None


def test_ratio_floor_does_not_apply_without_a_cap() -> None:
    """The property the floor's safety depends on. With no cap, `cap_50pct`
    cannot fire (it is guarded on cap > 0), so the ratio check is the only
    detection in the system. Suppressing small bursts there would leave a burn
    of 49c/hour invisible forever — roughly $350/month with nothing behind it.
    No cap, no floor: stay noisy but complete."""
    assert _should_flag(s_1h_cents=17, s_24h_cents=46, daily_cap_cents=0) == "ratio"


def test_ratio_floor_boundary_is_inclusive_at_the_floor() -> None:
    """`< _RATIO_FLOOR_CENTS` suppresses, so exactly at the floor still trips —
    matching the strict-inequality convention the other thresholds use."""
    assert _should_flag(s_1h_cents=50, s_24h_cents=100, daily_cap_cents=10_000) == "ratio"
    assert _should_flag(s_1h_cents=49, s_24h_cents=100, daily_cap_cents=10_000) is None


def test_ratio_floor_never_suppresses_a_real_burst() -> None:
    """A burst that actually matters is unaffected: $40 in an hour still trips
    with the floor in place."""
    assert _should_flag(s_1h_cents=4000, s_24h_cents=6000, daily_cap_cents=10_000) == "ratio"


def test_cap_branch_still_catches_what_the_floor_lets_through() -> None:
    """The floor's backstop, asserted rather than assumed: sustained spend below
    the ratio floor still trips the cap branch once it passes 50% of the cap."""
    # 40c/h for 24h = 960c, cap 1000c → 960 > 500. Ratio is flat so only cap fires.
    assert _should_flag(s_1h_cents=40, s_24h_cents=960, daily_cap_cents=1000) == "cap_50pct"
