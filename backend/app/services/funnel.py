"""Funnel aggregation helper.

Reads the existing ``events`` table (PostHog-shaped, migration 0029) and
produces a cohort drop-off summary keyed on the seven B18 events.

The funnel uses ``MIN(created_at) FILTER (WHERE event = '<name>') GROUP BY
account_id`` semantics — every account contributes at most one "first" row
per event. This matches PostHog's own funnel model: "first occurrence ever"
rather than "occurrence inside the window", so the funnel never reports a
user as "completing" an upgrade-click before they've signed up.

Cohort = the set of ``account_id``s that have a ``signup_completed`` event
in the window. (The audit spec uses the shorthand "signup"; the canonical
event name emitted from ``api/auth.py::verify_magic_link`` is
``signup_completed``.) Every funnel-row count is the size of the cohort
sub-set that has ever produced that event (regardless of when, before or
inside the window). Drop-off is computed as ``1 - (count / cohort_total)``.

By-day is keyed on ``DATE(created_at)`` of the FIRST occurrence of the
event for each cohort account, so the "Daily new completions" stack reads
as new-on-that-day-not-cumulative.

No FastAPI dependency — the admin endpoint just calls ``aggregate(db,
days)``; tests stub the Session and exercise the SQL via a fake execute.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

# Canonical funnel sequence. Order matters — the admin page renders the
# rows top-to-bottom in this order and computes drop-off vs the previous
# step. signup is always the cohort denominator. job_tailored is the
# concrete event name for what the audit calls "first_tailored_cv".
FUNNEL_EVENTS: tuple[str, ...] = (
    "signup_completed",
    "onboarding_completed",
    "coach_session_started",
    "coach_synthesis_completed",
    "job_tailored",
    "quota_exceeded",
    "upgrade_clicked",
)


def aggregate(db: Session, days: int) -> dict[str, Any]:
    """Compute the cohort drop-off summary for the last ``days`` days.

    Cohort = accounts whose first ``signup`` event lies inside the window.
    Every other funnel row counts cohort accounts whose first occurrence
    of that event exists at all (no upper bound on completion time) — a
    user who signs up today and synthesises tomorrow still completes the
    synthesis row.
    """
    if days <= 0:
        return _empty(days)

    since = datetime.now(UTC) - timedelta(days=days)

    # One query, one CTE per role:
    #   firsts:     first occurrence of each (account, event)
    #   cohort:     accounts whose first 'signup' lies inside the window
    #
    # The funnel join restricts firsts to cohort accounts, then groups
    # by event for the headline counts. by_day is sliced on the first
    # occurrence date — so a signup yesterday + an onboarding_complete
    # today shows up in today's "new onboarding completions" bar.
    sql = text(
        """
        WITH firsts AS (
            SELECT
                account_id,
                event,
                MIN(created_at) AS first_at
            FROM events
            WHERE account_id IS NOT NULL
              AND event = ANY(:events)
            GROUP BY account_id, event
        ),
        cohort AS (
            SELECT account_id, first_at
            FROM firsts
            WHERE event = 'signup_completed'
              AND first_at >= :since
        )
        SELECT
            firsts.event AS event,
            firsts.first_at AS first_at,
            firsts.account_id AS account_id
        FROM firsts
        JOIN cohort ON cohort.account_id = firsts.account_id
        """
    )
    rows = db.execute(sql, {"events": list(FUNNEL_EVENTS), "since": since}).all()

    # Re-aggregate in Python so the same query can drive both the headline
    # event totals and the by-day bar — keeps the SQL bounded to a single
    # round trip without a UNION ALL pyramid.
    headline: dict[str, set] = {ev: set() for ev in FUNNEL_EVENTS}
    by_day: dict[str, dict[str, int]] = {}
    for row in rows:
        ev = row.event
        aid = row.account_id
        first_at: datetime = row.first_at
        headline.setdefault(ev, set()).add(aid)
        day = first_at.strftime("%Y-%m-%d")
        bucket = by_day.setdefault(day, {ev: 0 for ev in FUNNEL_EVENTS})
        bucket[ev] = bucket.get(ev, 0) + 1

    cohort_total = len(headline.get("signup_completed", set()))
    funnel = []
    for ev in FUNNEL_EVENTS:
        accounts = len(headline.get(ev, set()))
        pct = (accounts / cohort_total) if cohort_total > 0 else 0.0
        funnel.append(
            {
                "event": ev,
                "accounts": accounts,
                "pct_of_cohort": round(pct, 4),
            }
        )

    return {
        "period_days": days,
        "cohort_total": cohort_total,
        "funnel": funnel,
        "by_day": dict(sorted(by_day.items())),
    }


def _empty(days: int) -> dict[str, Any]:
    return {
        "period_days": days,
        "cohort_total": 0,
        "funnel": [
            {"event": ev, "accounts": 0, "pct_of_cohort": 0.0}
            for ev in FUNNEL_EVENTS
        ],
        "by_day": {},
    }
