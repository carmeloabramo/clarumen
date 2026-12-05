"""Real-Postgres integration tests for the retention sweep.

services/retention.py implements the 90-day policies documented in
docs/06-auth.md and the auth_events / auth_sessions model docstrings but
previously never scheduled: anonymise old auth_events (account_id -> NULL)
and delete long-revoked sessions.

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`): the models use
Postgres-only types (INET, JSONB) and the sweep relies on real DELETE/UPDATE
rowcounts, neither of which SQLite reproduces. Assumes migrations applied.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_event import AuthEvent
from app.models.auth_session import AuthSession
from app.models.coach_session import CoachSession
from app.services import retention

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def test_sweep_anonymises_old_events_and_deletes_old_revoked_sessions(db) -> None:
    now = datetime.now(UTC)
    old = now - timedelta(days=120)
    recent = now - timedelta(days=10)

    acct = Account(email=f"retention-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    old_event = AuthEvent(
        account_id=aid, event_type="verify_success", created_at=old
    )
    recent_event = AuthEvent(
        account_id=aid, event_type="verify_success", created_at=recent
    )
    old_revoked = AuthSession(
        account_id=aid, created_at=old, last_seen_at=old, revoked_at=old
    )
    recent_revoked = AuthSession(
        account_id=aid, created_at=recent, last_seen_at=recent, revoked_at=recent
    )
    live_session = AuthSession(account_id=aid, created_at=old, last_seen_at=now)
    db.add_all([old_event, recent_event, old_revoked, recent_revoked, live_session])
    db.commit()
    old_event_id = old_event.id
    recent_event_id = recent_event.id
    old_revoked_id = old_revoked.id
    recent_revoked_id = recent_revoked.id
    live_session_id = live_session.id

    counts = retention.sweep(db, now=now)

    assert counts["auth_events_anonymised"] >= 1
    assert counts["revoked_sessions_deleted"] >= 1

    db.expire_all()
    # Old event anonymised; recent event keeps its account link.
    assert db.get(AuthEvent, old_event_id).account_id is None
    assert db.get(AuthEvent, recent_event_id).account_id == aid
    # Old revoked session gone; recent-revoked and live sessions survive.
    assert db.get(AuthSession, old_revoked_id) is None
    assert db.get(AuthSession, recent_revoked_id) is not None
    assert db.get(AuthSession, live_session_id) is not None

    # Idempotent: a second pass over the same data changes nothing new.
    again = retention.sweep(db, now=now)
    assert again["auth_events_anonymised"] == 0
    assert again["revoked_sessions_deleted"] == 0

    # Cleanup (Account CASCADE wipes the remaining sessions/events).
    db.delete(db.get(Account, aid))
    db.commit()


def test_sweep_deletes_old_closed_coach_sessions_only(db) -> None:
    """GDPR Art. 5(1)(e) — closed transcripts expire at 12 months.

    The three cases that matter are the three ways this could go wrong:
    an open session deleted at any age (data loss on work in progress), a
    recently-closed session deleted (loss of usable history), and an old
    closed session surviving (the gap this policy closes). Ages are chosen
    either side of COACH_SESSION_RETENTION_DAYS rather than hardcoded, so
    changing the constant does not silently un-test the boundary.
    """
    now = datetime.now(UTC)
    beyond = now - timedelta(days=retention.COACH_SESSION_RETENTION_DAYS + 30)
    within = now - timedelta(days=retention.COACH_SESSION_RETENTION_DAYS - 30)

    acct = Account(email=f"coach-retention-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    old_closed = CoachSession(
        account_id=aid, messages=[{"role": "user", "content": "old"}], status="closed"
    )
    recent_closed = CoachSession(
        account_id=aid, messages=[{"role": "user", "content": "recent"}], status="closed"
    )
    old_open = CoachSession(
        account_id=aid, messages=[{"role": "user", "content": "still going"}], status="open"
    )
    db.add_all([old_closed, recent_closed, old_open])
    db.commit()

    # updated_at carries a server_default AND onupdate, so it cannot be set
    # via the constructor — it is stamped by the DB on INSERT. Backdating has
    # to be a separate UPDATE, and `synchronize_session=False` keeps SQLAlchemy
    # from trying to reconcile the in-session objects with a value it did not
    # produce.
    db.query(CoachSession).filter(CoachSession.id.in_([old_closed.id, old_open.id])).update(
        {"updated_at": beyond}, synchronize_session=False
    )
    db.query(CoachSession).filter(CoachSession.id == recent_closed.id).update(
        {"updated_at": within}, synchronize_session=False
    )
    db.commit()

    old_closed_id, recent_closed_id, old_open_id = old_closed.id, recent_closed.id, old_open.id

    counts = retention.sweep(db, now=now)
    assert counts["coach_sessions_deleted"] >= 1

    db.expire_all()
    assert db.get(CoachSession, old_closed_id) is None, "old closed session should be swept"
    assert db.get(CoachSession, recent_closed_id) is not None, "within-window closed must survive"
    assert db.get(CoachSession, old_open_id) is not None, "an OPEN session is never swept by age"

    # Idempotent, like the policies above it.
    again = retention.sweep(db, now=now)
    assert again["coach_sessions_deleted"] == 0

    db.delete(db.get(Account, aid))
    db.commit()


def test_sweep_deletes_unpinned_memory_once_its_sources_are_gone(db) -> None:
    """Coach memory retention (owner decision 2026-12-05, ROPA item 8): a
    non-pinned entry goes once every source session is gone AND it hasn't been
    confirmed for COACH_SESSION_RETENTION_DAYS + the after-sources window.
    Each kept case is one way the rule could over-delete."""
    from app.models.coach_memory import CoachMemoryEntry

    now = datetime.now(UTC)
    window = (
        retention.COACH_SESSION_RETENTION_DAYS
        + retention.COACH_MEMORY_RETENTION_DAYS_AFTER_SOURCES
    )
    old = (now - timedelta(days=window + 10)).date()
    young = (now - timedelta(days=window - 10)).date()

    acct = Account(email=f"memory-retention-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    live = CoachSession(account_id=aid, messages=[], status="open")
    db.add(live)
    db.commit()
    gone_id = str(uuid4())  # a session retention already deleted

    def entry(text, *, observed, sources, pinned=False):
        e = CoachMemoryEntry(
            account_id=aid, context="coach", text=text, pinned=pinned,
            source_session_ids=sources, observed_at=observed,
        )
        db.add(e)
        return e

    expired = entry("old and orphaned", observed=old, sources=[gone_id])
    no_sources = entry("legacy backfill", observed=old, sources=[])
    pinned = entry("user's own words", observed=old, sources=[gone_id], pinned=True)
    still_live = entry("tied to an open session", observed=old, sources=[gone_id, str(live.id)])
    recent = entry("confirmed recently", observed=young, sources=[gone_id])
    db.commit()
    ids = {k: e.id for k, e in {
        "expired": expired, "no_sources": no_sources, "pinned": pinned,
        "still_live": still_live, "recent": recent,
    }.items()}

    counts = retention.sweep(db, now=now)
    assert counts["coach_memory_entries_deleted"] >= 2

    db.expire_all()
    assert db.get(CoachMemoryEntry, ids["expired"]) is None
    assert db.get(CoachMemoryEntry, ids["no_sources"]) is None
    assert db.get(CoachMemoryEntry, ids["pinned"]) is not None, "pinned lines are the user's"
    assert db.get(CoachMemoryEntry, ids["still_live"]) is not None, "a live source keeps it"
    assert db.get(CoachMemoryEntry, ids["recent"]) is not None, "inside the window"

    again = retention.sweep(db, now=now)
    assert again["coach_memory_entries_deleted"] == 0

    db.delete(db.get(Account, aid))
    db.commit()


def test_sweep_expires_old_flag_text_but_keeps_the_row_and_escalations(db) -> None:
    """Pre-launch audit #8: `api_write_flags.raw_value` (the user's own
    flagged text) had no retention policy."""
    from app.models.api_write_flag import APIWriteFlag
    from app.services.injection_filter import EXPIRED_MARKER

    now = datetime.now(UTC)
    old = now - timedelta(days=120)
    recent = now - timedelta(days=10)
    ref = uuid4()

    def _flag(created_at, status=None) -> APIWriteFlag:
        return APIWriteFlag(
            account_ref=ref, endpoint="POST /x", field_name="note",
            raw_value="my private words", matched_pattern="p",
            status=status, created_at=created_at,
        )

    old_flag, recent_flag, escalated = _flag(old), _flag(recent), _flag(old, "escalated")
    db.add_all([old_flag, recent_flag, escalated])
    db.commit()
    ids = (old_flag.id, recent_flag.id, escalated.id)

    counts = retention.sweep(db, now=now)
    assert counts["flag_texts_expired"] >= 1

    db.expire_all()
    assert db.get(APIWriteFlag, ids[0]).raw_value == EXPIRED_MARKER
    assert db.get(APIWriteFlag, ids[0]).matched_pattern == "p"  # audit row kept
    assert db.get(APIWriteFlag, ids[1]).raw_value == "my private words"
    assert db.get(APIWriteFlag, ids[2]).raw_value == "my private words"

    for i in ids:
        db.delete(db.get(APIWriteFlag, i))
    db.commit()


def test_account_erasure_blanks_flag_text(db) -> None:
    from app.models.api_write_flag import APIWriteFlag
    from app.services import injection_filter

    ref, other = uuid4(), uuid4()
    mine = APIWriteFlag(
        account_ref=ref, endpoint="POST /x", field_name="note",
        raw_value="my private words", matched_pattern="p",
    )
    theirs = APIWriteFlag(
        account_ref=other, endpoint="POST /x", field_name="note",
        raw_value="someone else", matched_pattern="p",
    )
    db.add_all([mine, theirs])
    db.commit()

    assert injection_filter.erase_for_account(db, ref) == 1
    db.commit()
    db.expire_all()
    assert db.get(APIWriteFlag, mine.id).raw_value == injection_filter.ERASED_MARKER
    assert db.get(APIWriteFlag, theirs.id).raw_value == "someone else"
    assert injection_filter.erase_for_account(db, ref) == 0  # idempotent

    for row in (mine, theirs):
        db.delete(db.get(APIWriteFlag, row.id))
    db.commit()
