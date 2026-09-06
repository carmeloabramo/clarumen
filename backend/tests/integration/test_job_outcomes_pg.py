"""Real-Postgres tests for migration 0201 (job outcomes).

Two things nothing else exercises:

1. **The CHECK constraints.** SQLite (the default suite) does not enforce the
   CHECKs the way Postgres does, and the vocabulary is the contract the
   frontend mirrors.
2. **`downgrade()`.** CI only ever goes forward; CLAUDE.md requires every
   migration to carry a downgrade. This walks 0201 → 0200 → 0201 and asserts
   the columns round-trip.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models.account import Account
from app.models.job import Job

pytestmark = pytest.mark.pg_integration

_BACKEND = Path(__file__).resolve().parents[2]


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
    acct = Account(email=f"outcomes-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    account_id = acct.id
    yield acct
    db.rollback()
    db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(account_id)})
    db.commit()


def _columns(db, table: str) -> set[str]:
    rows = db.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = :t"
        ),
        {"t": table},
    ).all()
    return {r[0] for r in rows}


def test_check_constraint_rejects_unknown_reason(db, account):
    db.add(Job(account_id=account.id, title="x", status="rejected", outcome_reason="bogus"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_check_constraint_rejects_unknown_pass_driver(db, account):
    db.add(
        Job(
            account_id=account.id,
            title="x",
            status="rejected",
            outcome_reason="passed",
            pass_driver="vibes",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_known_vocabulary_is_accepted(db, account):
    db.add(
        Job(
            account_id=account.id,
            title="x",
            status="rejected",
            outcome_reason="passed",
            pass_driver="fit",
            outcome_note="Too much travel.",
        )
    )
    db.commit()


def test_downgrade_and_upgrade_round_trip(db):
    assert {"outcome_reason", "pass_driver", "outcome_note", "outcome_recorded_at"} <= _columns(
        db, "jobs"
    )
    assert {"review_kind", "review_note"} <= _columns(db, "coach_commitments")
    db.close()
    subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0200"], cwd=_BACKEND, check=True
    )
    try:
        s = SessionLocal()
        try:
            assert "outcome_reason" not in _columns(s, "jobs")
            assert "review_kind" not in _columns(s, "coach_commitments")
        finally:
            s.close()
    finally:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=_BACKEND, check=True
        )
    s = SessionLocal()
    try:
        assert "outcome_reason" in _columns(s, "jobs")
        assert "review_kind" in _columns(s, "coach_commitments")
    finally:
        s.close()
