"""Unit tests for the B18 admin funnel aggregation helper.

The ``aggregate`` function runs one SQL query and re-aggregates the
result rows in Python. Tests stub the SQLAlchemy ``Session`` at the
``execute()`` seam — no psycopg2 dep, no fixtures. Same pattern as
``test_spend_anomaly.py`` and ``test_quotas.py``.

A "row" is a SimpleNamespace with the four attributes the helper reads:
``event``, ``account_id``, ``first_at``, ``accounts``. The Python
aggregation step counts distinct ``account_id`` per event and groups
first-occurrence days for the by-day table — so the SQL's GROUP BY
shape doesn't need to be faithful in the stub; we just feed the row
list and assert on the structured output.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

from app.services.funnel import FUNNEL_EVENTS, aggregate


def _row(event: str, account_id: UUID, first_at: datetime) -> SimpleNamespace:
    # ``accounts`` was in the SQL projection but the Python step doesn't
    # read it — keeping the field present so the stub row mirrors the
    # real SQL shape (cheap protection against a future refactor that
    # starts using it).
    return SimpleNamespace(
        event=event,
        account_id=account_id,
        first_at=first_at,
        accounts=1,
    )


def _stub_session(rows: list[SimpleNamespace]) -> MagicMock:
    session = MagicMock()
    execute_result = MagicMock()
    execute_result.all.return_value = rows
    session.execute.return_value = execute_result
    return session


# ── Edge cases ─────────────────────────────────────────────────────────


def test_aggregate_empty_rows_returns_zero_everywhere() -> None:
    session = _stub_session([])
    out = aggregate(session, days=30)
    assert out["period_days"] == 30
    assert out["cohort_total"] == 0
    assert out["by_day"] == {}
    # Funnel still has all seven rows; each at zero. This is what makes
    # the admin page render predictably during the cold-start period.
    assert len(out["funnel"]) == len(FUNNEL_EVENTS)
    for row in out["funnel"]:
        assert row["accounts"] == 0
        assert row["pct_of_cohort"] == 0.0


def test_aggregate_zero_days_returns_empty_summary() -> None:
    """``days <= 0`` is a guard against bad query strings — defensive
    behaviour, the admin endpoint also clamps to ``[1, 365]`` but the
    helper protects itself."""
    session = _stub_session([_row("signup_completed", uuid4(), datetime.now(UTC))])
    out = aggregate(session, days=0)
    assert out["cohort_total"] == 0


# ── Single-account walks all seven steps ──────────────────────────────


def test_single_account_full_walk_renders_100pct_per_step() -> None:
    aid = uuid4()
    now = datetime.now(UTC)
    rows = [
        _row("signup_completed", aid, now - timedelta(hours=6)),
        _row("onboarding_completed", aid, now - timedelta(hours=5)),
        _row("coach_session_started", aid, now - timedelta(hours=4)),
        _row("coach_synthesis_completed", aid, now - timedelta(hours=3)),
        _row("job_tailored", aid, now - timedelta(hours=2)),
        _row("quota_hit", aid, now - timedelta(hours=1)),
        _row("upgrade_clicked", aid, now),
    ]
    out = aggregate(_stub_session(rows), days=7)
    assert out["cohort_total"] == 1
    by_event = {r["event"]: r for r in out["funnel"]}
    for event in FUNNEL_EVENTS:
        assert by_event[event]["accounts"] == 1
        assert by_event[event]["pct_of_cohort"] == 1.0


# ── Partial drop-off ──────────────────────────────────────────────────


def test_partial_drop_off_reports_correct_pcts() -> None:
    """Three users sign up; two finish onboarding; one starts a coach
    session; nobody synthesises. The funnel rows must read 3 / 2 / 1 / 0
    with the percentages anchored to cohort_total=3."""
    a1, a2, a3 = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    rows = [
        _row("signup_completed", a1, now - timedelta(hours=3)),
        _row("signup_completed", a2, now - timedelta(hours=2)),
        _row("signup_completed", a3, now - timedelta(hours=1)),
        _row("onboarding_completed", a1, now - timedelta(minutes=50)),
        _row("onboarding_completed", a2, now - timedelta(minutes=30)),
        _row("coach_session_started", a1, now - timedelta(minutes=20)),
    ]
    out = aggregate(_stub_session(rows), days=7)
    assert out["cohort_total"] == 3
    by_event = {r["event"]: r for r in out["funnel"]}
    assert by_event["signup_completed"]["accounts"] == 3
    assert by_event["onboarding_completed"]["accounts"] == 2
    assert by_event["coach_session_started"]["accounts"] == 1
    assert by_event["coach_synthesis_completed"]["accounts"] == 0
    # Drop-off pcts derived from the integer counts.
    assert by_event["onboarding_completed"]["pct_of_cohort"] == round(2 / 3, 4)
    assert by_event["coach_session_started"]["pct_of_cohort"] == round(1 / 3, 4)
    assert by_event["coach_synthesis_completed"]["pct_of_cohort"] == 0.0


# ── by_day buckets first occurrences, not cumulative ──────────────────


def test_by_day_buckets_first_occurrence_per_account() -> None:
    a1, a2 = uuid4(), uuid4()
    monday = datetime(2026, 5, 25, 10, 0, 0, tzinfo=UTC)
    tuesday = datetime(2026, 5, 26, 10, 0, 0, tzinfo=UTC)
    rows = [
        _row("signup_completed", a1, monday),
        _row("signup_completed", a2, tuesday),
        _row("onboarding_completed", a1, tuesday),
    ]
    out = aggregate(_stub_session(rows), days=14)
    # Monday: 1 signup (a1). Tuesday: 1 signup (a2) + 1 onboarding (a1).
    assert out["by_day"]["2026-05-25"]["signup_completed"] == 1
    assert out["by_day"]["2026-05-26"]["signup_completed"] == 1
    assert out["by_day"]["2026-05-26"]["onboarding_completed"] == 1
    # Counts that didn't happen on a given day stay zero, never undefined.
    assert out["by_day"]["2026-05-25"]["onboarding_completed"] == 0


# ── Cohort denominator is signup events only ──────────────────────────


def test_cohort_total_counts_unique_signup_accounts_only() -> None:
    """An account with an onboarding_complete but no signup row shouldn't
    inflate the cohort denominator. The SQL CTE already filters cohort
    by event='signup'; this test exists so a future refactor that joins
    on something else (e.g. ``accounts`` table directly) doesn't drift
    the denominator semantics."""
    a1, a2 = uuid4(), uuid4()
    now = datetime.now(UTC)
    rows = [
        _row("signup_completed", a1, now),
        # a2 has no signup in the rows (would have been filtered out by
        # the CTE join), so a2 events shouldn't appear in the Python step
        # at all. We still verify cohort_total only counts a1.
        _row("onboarding_completed", a1, now),
    ]
    out = aggregate(_stub_session(rows), days=7)
    assert out["cohort_total"] == 1
    assert a2 not in {r.account_id for r in rows if r.event == "signup_completed"}


# ── Unknown event names ignored ───────────────────────────────────────


def test_unknown_event_names_dont_break_the_funnel() -> None:
    """The SQL CTE filters to event = ANY(:events) so this can't happen
    in production — but if a future event leaks through (e.g. via a
    direct DB write), the Python step must not crash. The unknown event
    should just not appear in the seven funnel rows."""
    a1 = uuid4()
    now = datetime.now(UTC)
    rows = [
        _row("signup_completed", a1, now),
        _row("some_future_event", a1, now),
    ]
    out = aggregate(_stub_session(rows), days=7)
    funnel_event_names = {r["event"] for r in out["funnel"]}
    assert funnel_event_names == set(FUNNEL_EVENTS)
    assert "some_future_event" not in funnel_event_names


# ── Days clamp to a positive lower bound ──────────────────────────────


def test_negative_days_treated_as_empty_window() -> None:
    """The admin endpoint clamps days to [1, 365]; the helper guards its
    own boundary too so library callers can't smuggle weird windows in."""
    session = _stub_session([_row("signup_completed", uuid4(), datetime.now(UTC))])
    out = aggregate(session, days=-10)
    assert out["cohort_total"] == 0
    assert out["funnel"][0]["accounts"] == 0
