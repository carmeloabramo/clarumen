"""Real-Postgres test for the P1-16 fix (Batch 5).

`_get_or_create_linkedin` used to commit inside the helper; it now only
flushes and the routes own the transaction. The GET route gained an
explicit commit so a pure read still persists the lazy-created row —
this test pins that behaviour: a rollback after the call must NOT erase
the row. Runs only in the CI `backend-pg` job (PG-UUID columns don't
exist on the SQLite unit DB).
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.api.strategy import get_linkedin_profile
from app.db import SessionLocal
from app.models.account import Account
from app.models.linkedin_profile import LinkedInProfile

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def account(db):
    a = Account(email=f"li-it-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()  # cascades to linkedin_profiles


def test_get_lazy_create_survives_rollback(db, account) -> None:
    aid = account.id
    out = get_linkedin_profile(aid=aid, db=db)
    assert out.headline == ""
    assert out.top_skills == []

    # If the route forgot to commit (helper only flushes since P1-16),
    # this rollback erases the row and the assertion below fails.
    db.rollback()
    row = db.execute(
        select(LinkedInProfile).where(LinkedInProfile.account_id == aid)
    ).scalar_one_or_none()
    assert row is not None, (
        "GET /strategy/linkedin/profile no longer persists the lazy-created "
        "row — the helper flushes only; the route must commit (P1-16)."
    )


def test_get_existing_row_is_returned_not_recreated(db, account) -> None:
    aid = account.id
    first = get_linkedin_profile(aid=aid, db=db)
    assert first.headline == ""

    row = db.execute(
        select(LinkedInProfile).where(LinkedInProfile.account_id == aid)
    ).scalar_one()
    row.headline = "Existing headline"
    db.commit()

    second = get_linkedin_profile(aid=aid, db=db)
    assert second.headline == "Existing headline"
