"""Real-Postgres tests for migration 0288: the per-account MCP access checkbox
and the platform MCP kill switch.

- both default off (merging changes nothing for anyone);
- Admin -> Users can tick and untick `mcp_access`, and each change is audited
  as `mcp_access_changed` with the admin who made it;
- Admin -> Settings round-trips `mcp_enabled`, and an omitted field leaves it
  unchanged.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select, text
from starlette.requests import Request

from app.api.admin import AdminAccountUpdate, PlatformConfigUpdate, update_account, update_settings
from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_event import AuthEvent
from app.models.platform import PlatformConfig

pytestmark = pytest.mark.pg_integration


def _request() -> Request:
    return Request({
        "type": "http", "method": "PATCH", "path": "/admin/accounts",
        "headers": [(b"user-agent", b"pytest")], "client": ("127.0.0.1", 1),
    })


@pytest.fixture()
def db():
    s = SessionLocal()
    row = s.get(PlatformConfig, 1)
    saved = bool(row.mcp_enabled)
    try:
        yield s
    finally:
        s.rollback()
        s.get(PlatformConfig, 1).mcp_enabled = saved
        s.commit()
        s.close()


@pytest.fixture()
def accounts(db):
    tag = uuid4().hex[:10]
    admin = Account(email=f"mcp-admin-{tag}@example.test", is_admin=True)
    user = Account(email=f"mcp-user-{tag}@example.test")
    db.add_all([admin, user])
    db.commit()
    yield admin, user
    for a in (admin, user):
        db.execute(text("DELETE FROM auth_events WHERE account_id = :id"), {"id": str(a.id)})
        db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def _set(db, admin, user, value: bool):
    body = AdminAccountUpdate(mcp_access=value)
    return update_account(user.id, body, _request(), admin=admin, db=db)


def test_both_default_off(db, accounts) -> None:
    _, user = accounts
    db.refresh(user)
    assert user.mcp_access is False
    default = db.execute(text(
        "SELECT column_default FROM information_schema.columns "
        "WHERE table_name = 'platform_config' AND column_name = 'mcp_enabled'"
    )).scalar_one()
    assert default == "false"


def test_admin_ticks_and_unticks_mcp_access_and_it_is_audited(db, accounts) -> None:
    admin, user = accounts
    assert _set(db, admin, user, True).mcp_access is True
    assert _set(db, admin, user, False).mcp_access is False

    events = db.execute(
        select(AuthEvent).where(AuthEvent.account_id == user.id,
                                AuthEvent.event_type == "mcp_access_changed")
        .order_by(AuthEvent.created_at)
    ).scalars().all()
    assert [(e.meta["from"], e.meta["to"]) for e in events] == [(False, True), (True, False)]
    assert all(e.meta["by_admin"] == str(admin.id) for e in events)


def test_unchanged_value_writes_no_audit_row(db, accounts) -> None:
    admin, user = accounts
    _set(db, admin, user, False)
    n = db.execute(
        select(AuthEvent).where(AuthEvent.account_id == user.id,
                                AuthEvent.event_type == "mcp_access_changed")
    ).scalars().all()
    assert n == []


def _put(db, **kw):
    base = {"global_daily_budget_cents": 0, "account_daily_budget_cents": 0,
            "coach_max_chars_per_message": 4000, "coach_max_turns_per_session": 50}
    return update_settings(PlatformConfigUpdate(**{**base, **kw}), _=None, db=db)


def test_kill_switch_round_trips_and_omitted_is_unchanged(db) -> None:
    assert _put(db, mcp_enabled=True).mcp_enabled is True
    assert _put(db).mcp_enabled is True
    assert _put(db, mcp_enabled=False).mcp_enabled is False
