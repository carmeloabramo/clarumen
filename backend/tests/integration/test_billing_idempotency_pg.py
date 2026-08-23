"""Real-Postgres tests for Stripe webhook idempotency.

These exist because the unit tests could not have caught the bug they guard
(2026-08-23). `record_event_once` used `INSERT ... ON CONFLICT DO NOTHING` and
read `rowcount` to decide whether the insert happened. `rowcount` is not
dependable for that statement — it can come back -1, and `-1 > 0` is False, so
**every** event read as a duplicate.

The failure compounded: returning False made the caller return early *before
committing*, so no row was ever written. Every event was simultaneously brand
new and permanently "already handled". Nothing raised, nothing 500'd, Stripe got
its 200 — entitlements simply never applied.

No unit test could see it. The SQLite suite never runs `pg_insert`, and the
source-inspection guard in tests/api/test_billing_webhook.py asserted the
statement *shape* — `on_conflict_do_nothing` present, no `select(` — which was
true the whole time. The defect lived entirely in what Postgres returns.

CI-only (marker `pg_integration`); assumes migrations applied (head >= 0198,
which creates stripe_events).
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import SessionLocal
from app.services import billing

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _event(event_id: str, etype: str = "customer.subscription.updated") -> dict:
    return {"id": event_id, "type": etype}


def test_a_new_event_is_claimed(db) -> None:
    """The case that was broken. A brand-new event id MUST return True — this
    is the whole gate on whether the handler runs at all."""
    eid = f"evt_test_{uuid4().hex[:16]}"
    try:
        assert billing.record_event_once(db, _event(eid)) is True, (
            "a fresh event id was reported as already handled — the handler "
            "would never run and entitlements would silently never apply"
        )
        db.commit()
    finally:
        with SessionLocal() as cleanup:
            cleanup.execute(text("DELETE FROM stripe_events WHERE id = :i"), {"i": eid})
            cleanup.commit()


def test_a_replayed_event_is_refused(db) -> None:
    """The other direction, and the reason the table exists. Stripe retries
    until it gets a 2xx, so the second delivery must not re-apply."""
    eid = f"evt_test_{uuid4().hex[:16]}"
    try:
        assert billing.record_event_once(db, _event(eid)) is True
        db.commit()
        assert billing.record_event_once(db, _event(eid)) is False
    finally:
        with SessionLocal() as cleanup:
            cleanup.execute(text("DELETE FROM stripe_events WHERE id = :i"), {"i": eid})
            cleanup.commit()


def test_the_claim_actually_persists_a_row(db) -> None:
    """Guards the compounding half of the bug. Returning False early meant the
    caller never committed, so the table stayed empty — which is why the same
    event could be 'already handled' on every single delivery forever. A True
    return must be backed by a row that survives the commit."""
    eid = f"evt_test_{uuid4().hex[:16]}"
    try:
        assert billing.record_event_once(db, _event(eid, "invoice.payment_failed")) is True
        db.commit()

        with SessionLocal() as check:
            row = check.execute(
                text("SELECT event_type FROM stripe_events WHERE id = :i"), {"i": eid}
            ).first()
        assert row is not None, "claimed but never persisted"
        assert row[0] == "invoice.payment_failed", "event_type must be recorded for debugging"
    finally:
        with SessionLocal() as cleanup:
            cleanup.execute(text("DELETE FROM stripe_events WHERE id = :i"), {"i": eid})
            cleanup.commit()


def test_a_rolled_back_claim_leaves_no_marker(db) -> None:
    """The transaction property the whole design rests on.

    The marker and the handler share one transaction so a failed handler rolls
    the marker back and Stripe's retry can process the event properly. If the
    marker survived a rollback, a transient failure would lose the event
    permanently — the retry would be skipped as a duplicate, silently.
    """
    eid = f"evt_test_{uuid4().hex[:16]}"
    assert billing.record_event_once(db, _event(eid)) is True
    db.rollback()

    with SessionLocal() as check:
        row = check.execute(
            text("SELECT id FROM stripe_events WHERE id = :i"), {"i": eid}
        ).first()
    assert row is None, (
        "the marker outlived its transaction — a failed handler would make "
        "Stripe's retry skip the event as a duplicate and lose it"
    )
