"""Real-Postgres integration tests for invite-code redemption.

Exercises the atomic claim + every reject branch against real Postgres — the
`UPDATE ... WHERE uses < max_uses ... RETURNING` and the CHECK constraints don't
reproduce on SQLite, so these are CI-only (marker `pg_integration`). Assumes
migrations applied.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.db import SessionLocal
from app.models.invite_code import InviteCode
from app.services import invites

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _cleanup(db, code_id) -> None:
    row = db.get(InviteCode, code_id)
    if row is not None:
        db.delete(row)
        db.commit()


def test_single_use_code_claims_once_then_exhausts(db) -> None:
    row, raw = invites.mint(db, label="it-single", max_uses=1)
    db.commit()
    cid = row.id

    claimed = invites.claim(db, raw)
    assert claimed is not None and claimed.id == cid and claimed.uses == 1
    db.commit()

    # A second redemption of a max_uses=1 code is rejected (the WHERE guard).
    assert invites.claim(db, raw) is None
    _cleanup(db, cid)


def test_unknown_code_is_rejected(db) -> None:
    assert invites.claim(db, "definitely-not-a-real-invite-code") is None


def test_revoked_code_is_rejected(db) -> None:
    row, raw = invites.mint(db, label="it-revoked", max_uses=5)
    db.commit()
    assert invites.revoke(db, row.id) is True
    db.commit()
    assert invites.claim(db, raw) is None
    _cleanup(db, row.id)


def test_expired_code_is_rejected(db) -> None:
    row, raw = invites.mint(
        db, label="it-expired", max_uses=5,
        expires_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db.commit()
    assert invites.claim(db, raw) is None
    _cleanup(db, row.id)


def test_multi_use_code_counts_down_to_exhaustion(db) -> None:
    row, raw = invites.mint(db, label="it-batch", max_uses=3)
    db.commit()
    cid = row.id

    for expected in (1, 2, 3):
        claimed = invites.claim(db, raw)
        assert claimed is not None and claimed.uses == expected
        db.commit()

    assert invites.claim(db, raw) is None  # 4th rejected
    _cleanup(db, cid)
