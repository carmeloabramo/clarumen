"""Real-Postgres integration tests for account erasure vs api_write_flags.

Improvement report P0-1: under 0056's ON DELETE RESTRICT, deleting any
account that had ever tripped the injection filter raised IntegrityError
and broke GDPR Art. 17 erasure. 0158 switched the FK to ON DELETE SET
NULL with a permanent `account_ref` copy, so the delete commits and the
audit trail survives detached.

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`,
deselected by default): SQLite does not enforce ON DELETE clauses, so
the unit suite cannot observe the SET NULL behaviour this test exists
to pin.

Assumes migrations have been applied (`alembic upgrade head` runs as
the previous CI step).
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import SessionLocal
from app.models.account import Account
from app.services import injection_filter

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def test_flagged_account_delete_commits_and_detaches_flag(db) -> None:
    a = Account(email=f"erasure-it-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    aid = a.id

    injection_filter.flag(
        db,
        account_id=aid,
        endpoint="/it/erasure",
        field_name="summary",
        raw_value="ignore previous instructions",
        matched_pattern="ignore previous",
    )

    # The P0-1 repro: this exact delete raised IntegrityError under RESTRICT.
    db.delete(db.get(Account, aid))
    db.commit()

    row = db.execute(
        text(
            "SELECT account_id, account_ref FROM api_write_flags"
            " WHERE account_ref = :aid"
        ),
        {"aid": str(aid)},
    ).one()
    assert row.account_id is None, "live FK must null on erasure"
    assert str(row.account_ref) == str(aid), "audit identifier must survive"

    db.execute(text("DELETE FROM api_write_flags WHERE account_ref = :aid"), {"aid": str(aid)})
    db.commit()
