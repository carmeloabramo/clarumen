"""Unit tests for the invite-code service (no DB).

The atomic `claim` SQL is exercised against real Postgres in
tests/integration/test_invites_pg.py; here we cover the pure branches: the
empty-code short-circuit, mint's hashing + clamping, and revoke's idempotency.
"""
from __future__ import annotations

from uuid import uuid4

from app.models.account import hash_token
from app.models.invite_code import InviteCode
from app.services import invites


class _NoDB:
    """A db that explodes on any attribute access — proves a short-circuit."""

    def __getattr__(self, name):  # noqa: ANN001
        raise AssertionError(f"db.{name} should not be touched")


def test_claim_blank_code_short_circuits_before_db() -> None:
    assert invites.claim(_NoDB(), "") is None
    assert invites.claim(_NoDB(), None) is None
    assert invites.claim(_NoDB(), "   ") is None


class _FakeSession:
    def __init__(self) -> None:
        self.added: list = []
        self.flushed = False

    def add(self, obj) -> None:  # noqa: ANN001
        self.added.append(obj)

    def flush(self) -> None:
        self.flushed = True


def test_mint_hashes_raw_and_clamps_max_uses() -> None:
    db = _FakeSession()
    row, raw = invites.mint(db, label="  Aunt Mary  ", max_uses=0)
    assert isinstance(raw, str) and raw
    assert row.code_hash == hash_token(raw)  # only the hash is stored
    assert row.label == "Aunt Mary"  # trimmed
    assert row.max_uses == 1  # clamped up from 0
    assert db.added == [row] and db.flushed


def test_mint_label_fallback() -> None:
    row, _ = invites.mint(_FakeSession(), label="   ")
    assert row.label == "unlabeled"


class _FakeGetSession:
    def __init__(self, row) -> None:  # noqa: ANN001
        self._row = row

    def get(self, _model, _pk):  # noqa: ANN001
        return self._row


def test_revoke_missing_returns_false() -> None:
    assert invites.revoke(_FakeGetSession(None), uuid4()) is False


def test_revoke_is_idempotent() -> None:
    row = InviteCode(code_hash="x", label="l", max_uses=1)
    db = _FakeGetSession(row)
    assert invites.revoke(db, uuid4()) is True
    assert row.revoked_at is not None
    first = row.revoked_at
    assert invites.revoke(db, uuid4()) is True  # second call no-ops the timestamp
    assert row.revoked_at == first
