"""Time-based retention sweep for auth audit data and product analytics.

Three policies, all 90 days:

  - auth_events: anonymise (account_id -> NULL) rows older than 90 days. The
    row itself (event_type, ip, ua, timeline) stays for aggregate forensics;
    only the link to a specific person is dropped.
  - auth_sessions: delete revoked sessions older than 90 days. They are already
    dead (every reader filters revoked_at IS NULL); keeping them forever just
    grows the table.
  - events (product analytics, P4): anonymise (account_id + distinct_id ->
    NULL) rows older than 90 days. Aggregate counts (funnel, surface usage)
    survive; the pseudonymous link doesn't outlive its purpose. This states
    the explicit retention position the DPIA draft flags as open, and keeps
    the Privacy page's "aggregated, pseudonymous" claim honest as P4's
    surface-view telemetry multiplies event volume.

Idempotent and safe to run on any schedule — the worker calls it daily. If the
worker is scaled to N replicas each runs it; the second pass simply matches
zero rows.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.models.auth_event import AuthEvent
from app.models.auth_session import AuthSession
from app.models.event import Event

log = logging.getLogger(__name__)

AUTH_EVENT_RETENTION_DAYS = 90
REVOKED_SESSION_RETENTION_DAYS = 90
EVENTS_RETENTION_DAYS = 90


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Run both retention policies. Returns counts for observability."""
    now = now or datetime.now(UTC)
    event_cutoff = now - timedelta(days=AUTH_EVENT_RETENTION_DAYS)
    session_cutoff = now - timedelta(days=REVOKED_SESSION_RETENTION_DAYS)

    anonymised = (
        db.execute(
            update(AuthEvent)
            .where(
                AuthEvent.account_id.is_not(None),
                AuthEvent.created_at < event_cutoff,
            )
            .values(account_id=None)
        ).rowcount
        or 0
    )

    deleted_sessions = (
        db.execute(
            delete(AuthSession).where(
                AuthSession.revoked_at.is_not(None),
                AuthSession.revoked_at < session_cutoff,
            )
        ).rowcount
        or 0
    )

    analytics_cutoff = now - timedelta(days=EVENTS_RETENTION_DAYS)
    analytics_anonymised = (
        db.execute(
            update(Event)
            .where(
                Event.account_id.is_not(None),
                Event.created_at < analytics_cutoff,
            )
            .values(account_id=None, distinct_id=None)
        ).rowcount
        or 0
    )

    db.commit()
    counts = {
        "auth_events_anonymised": anonymised,
        "revoked_sessions_deleted": deleted_sessions,
        "analytics_events_anonymised": analytics_anonymised,
    }
    if anonymised or deleted_sessions or analytics_anonymised:
        log.info("retention sweep: %s", counts)
    return counts
