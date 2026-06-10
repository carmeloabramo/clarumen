"""Funnel aggregation helper.

Reads the existing ``events`` table (PostHog-shaped, migration 0029) and
produces a cohort drop-off summary keyed on the seven B18 events.

The funnel uses ``MIN(created_at) FILTER (WHERE event = '<name>') GROUP BY
account_id`` semantics — every account contributes at most one "first" row
per event. This matches PostHog's own funnel model: "first occurrence"
rather than "every occurrence", so the funnel never reports a user as
"completing" an upgrade-click before they've signed up. Since the Batch 6
cleanup the ``firsts`` scan is bounded to the window: for cohort members
(first signup inside the window) every well-ordered downstream first is
post-signup and therefore inside the window too, so the bound only drops
anomalous pre-signup events (backfill / clock skew) — and stops the CTE
from full-scanning ``events`` as the table grows.

``weekly_cohorts`` is the second, older funnel (weekly signup cohorts ×
four milestones) backing ``GET /admin/analytics`` — moved here from an
inline CTE in ``api/admin.py`` so both funnel implementations live in one
module (improvement-report P2).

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
              -- Window bound (Batch 6): semantics-preserving for cohort
              -- members — their signup is >= :since by definition and
              -- well-ordered downstream firsts follow signup. Only
              -- anomalous pre-signup events are dropped; the win is not
              -- full-scanning events as it grows.
              AND created_at >= :since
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


# Weekly-cohort milestone funnel: signups in the window bucketed by
# Monday-of-week, then left-joined to each account's first occurrence of
# each downstream milestone. Postgres-specific (date_trunc); fine — we're
# targeting Postgres 16. Note: the legacy `profile_created` milestone was
# removed in Phase 1.8 since profile is no longer a separate entity.
# Downstream activity (job_created, coach_message_sent, etc.) is the new
# funnel. Moved verbatim from api/admin.py (Batch 6); the only change is
# `NOW() - INTERVAL '30 days'` → :since so the window is a parameter like
# aggregate()'s.
_WEEKLY_COHORT_SQL = """
WITH signups AS (
  SELECT account_id, MIN(created_at) AS signup_at
  FROM events
  WHERE event = 'signup_completed' AND account_id IS NOT NULL
  GROUP BY account_id
),
cohorts AS (
  SELECT account_id, date_trunc('week', signup_at) AS cohort_week
  FROM signups
  WHERE signup_at >= :since
),
milestones AS (
  SELECT account_id, event, MIN(created_at) AS first_at
  FROM events
  WHERE account_id IS NOT NULL
    AND event IN ('job_created','job_assessed','coach_message_sent','login_completed')
  GROUP BY account_id, event
)
SELECT
  c.cohort_week::date AS cohort_week,
  COUNT(DISTINCT c.account_id) AS cohort_size,
  COUNT(DISTINCT CASE WHEN m.event = 'job_created'          THEN m.account_id END) AS job_created,
  COUNT(DISTINCT CASE WHEN m.event = 'job_assessed'         THEN m.account_id END) AS job_assessed,
  COUNT(DISTINCT CASE WHEN m.event = 'coach_message_sent' THEN m.account_id END)
    AS coach_message_sent,
  COUNT(DISTINCT CASE WHEN m.event = 'login_completed'      THEN m.account_id END) AS return_visit
FROM cohorts c
LEFT JOIN milestones m
  ON c.account_id = m.account_id
  -- Scope to post-signup occurrences only. Without this filter a pre-signup
  -- event (legacy data, manual backfill, clock skew, re-registration) would
  -- silently count as a conversion and conversion % could exceed 100.
  AND m.first_at >= (SELECT signup_at FROM signups WHERE account_id = c.account_id)
GROUP BY c.cohort_week
ORDER BY c.cohort_week DESC
"""


def weekly_cohorts(db: Session, days: int = 30) -> list[Any]:
    """Weekly-cohort milestone rows for ``GET /admin/analytics``.

    Returns raw result rows (cohort_week / cohort_size / four milestone
    counts); the route shapes them into its Pydantic ``FunnelRow``. Kept
    Pydantic-free like the rest of this module.
    """
    since = datetime.now(UTC) - timedelta(days=days)
    return list(db.execute(text(_WEEKLY_COHORT_SQL), {"since": since}).all())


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
