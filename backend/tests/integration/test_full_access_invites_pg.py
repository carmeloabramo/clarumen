"""Full-access invite codes (owner decision Dec 5 2026): step-up, single-use,
expiry within 30 days, and an audit row on mint."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from app.api.admin import InviteCreate, create_invite
from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_event import AuthEvent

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
def admin(db):
    a = Account(email=f"inv-admin-{uuid4().hex[:10]}@example.test", is_admin=True)
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM invite_codes WHERE created_by = :id"), {"id": str(a.id)})
    db.execute(text("DELETE FROM auth_events WHERE account_id = :id"), {"id": str(a.id)})
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def _session(minutes_old: int) -> SimpleNamespace:
    return SimpleNamespace(created_at=datetime.now(UTC) - timedelta(minutes=minutes_old))


_REQ = SimpleNamespace(
    headers={}, client=SimpleNamespace(host="127.0.0.1"), state=SimpleNamespace()
)


def _mint(db, admin, minutes_old: int = 5, **kw):
    body = InviteCreate(label="comp", grants_full_access=True, **kw)
    return create_invite(body, _REQ, admin=admin, session_row=_session(minutes_old), db=db)


def test_full_access_mint_needs_recent_sign_in(db, admin) -> None:
    with pytest.raises(HTTPException) as e:
        _mint(db, admin, minutes_old=120)
    assert e.value.detail == "reauth_required"


def test_full_access_codes_are_single_use(db, admin) -> None:
    with pytest.raises(HTTPException) as e:
        _mint(db, admin, max_uses=5)
    assert e.value.status_code == 422


def test_full_access_codes_expire_within_30_days(db, admin) -> None:
    with pytest.raises(HTTPException) as e:
        _mint(db, admin, expires_at=datetime.now(UTC) + timedelta(days=60))
    assert e.value.status_code == 422


def test_full_access_mint_defaults_expiry_and_is_audited(db, admin) -> None:
    out = _mint(db, admin)
    exp = out.invite.expires_at
    assert exp is not None
    assert timedelta(days=13) < exp - datetime.now(UTC) <= timedelta(days=14)
    events = db.execute(
        select(AuthEvent).where(
            AuthEvent.account_id == admin.id,
            AuthEvent.event_type == "full_access_invite_minted",
        )
    ).scalars().all()
    assert len(events) == 1


def test_free_tier_codes_keep_plain_admin(db, admin) -> None:
    body = InviteCreate(label="beta", max_uses=50)
    out = create_invite(body, _REQ, admin=admin, session_row=_session(600), db=db)
    assert out.invite.max_uses == 50 and out.invite.expires_at is None
