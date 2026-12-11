"""Real-Postgres tests for MCP personal access tokens (migration 0289).

- a token resolves to its account only while every access condition holds:
  platform switch on, the account's MCP checkbox ticked, good standing, not a
  demo account, token not revoked;
- only the hash is stored; the raw token is returned once;
- the create endpoint refuses accounts without access, caps active tokens, and
  audits create and revoke;
- revoked tokens are swept after 90 days.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from starlette.requests import Request

from app.api.connected_apps import TokenCreate, create_token, list_connected_apps, revoke_token
from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_event import AuthEvent
from app.models.mcp_token import MCPToken
from app.models.platform import PlatformConfig
from app.services import mcp_auth, retention

pytestmark = pytest.mark.pg_integration


def _request() -> Request:
    return Request({
        "type": "http", "method": "POST", "path": "/api/connected-apps/tokens",
        "headers": [(b"user-agent", b"pytest")], "client": ("127.0.0.1", 1),
    })


@pytest.fixture()
def db():
    s = SessionLocal()
    row = s.get(PlatformConfig, 1)
    saved = bool(row.mcp_enabled)
    row.mcp_enabled = True
    s.commit()
    try:
        yield s
    finally:
        s.rollback()
        s.get(PlatformConfig, 1).mcp_enabled = saved
        s.commit()
        s.close()


@pytest.fixture()
def account(db):
    acct = Account(email=f"mcp-tok-{uuid4().hex[:10]}@example.test", mcp_access=True)
    db.add(acct)
    db.commit()
    yield acct
    db.execute(text("DELETE FROM auth_events WHERE account_id = :id"), {"id": str(acct.id)})
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(acct.id)})
    db.commit()


def _issue(db, account, **kw):
    row, raw = mcp_auth.issue_token(db, account, name=kw.pop("name", "Hermes"), **kw)
    db.commit()
    return row, raw


def test_only_the_hash_is_stored_and_the_token_resolves(db, account) -> None:
    row, raw = _issue(db, account)
    assert raw.startswith("clm_") and len(raw) > 40
    assert row.token_hash == mcp_auth.hash_token(raw) and raw not in row.token_hash
    assert row.token_prefix == raw[:12]
    assert row.scopes == "profile:read profile:write jobs:read jobs:write"
    tok, acct = mcp_auth.resolve_token(db, raw)
    assert tok.id == row.id and acct.id == account.id
    assert tok.last_used_at is not None


@pytest.mark.parametrize(
    "breaker",
    ["switch_off", "unticked", "suspended", "demo", "revoked", "unknown", "no_prefix"],
)
def test_resolve_refuses_when_any_condition_fails(db, account, breaker) -> None:
    _, raw = _issue(db, account)
    if breaker == "switch_off":
        db.get(PlatformConfig, 1).mcp_enabled = False
    elif breaker == "unticked":
        account.mcp_access = False
    elif breaker == "suspended":
        account.subscription_status = "inactive"
    elif breaker == "demo":
        account.is_demo = True
    elif breaker == "revoked":
        db.execute(text("UPDATE mcp_tokens SET revoked_at = now() WHERE account_id = :a"),
                   {"a": str(account.id)})
    elif breaker == "unknown":
        raw = "clm_" + "x" * 43
    elif breaker == "no_prefix":
        raw = raw[4:]
    db.commit()
    assert mcp_auth.resolve_token(db, raw) is None


def test_access_returns_when_the_box_is_ticked_again(db, account) -> None:
    _, raw = _issue(db, account)
    account.mcp_access = False
    db.commit()
    assert mcp_auth.resolve_token(db, raw) is None
    account.mcp_access = True
    db.commit()
    assert mcp_auth.resolve_token(db, raw) is not None


def test_unknown_scope_is_rejected_and_subset_is_kept_in_order(db, account) -> None:
    with pytest.raises(ValueError):
        mcp_auth.issue_token(db, account, name="x", scopes=["admin"])
    row, _ = _issue(db, account, scopes=["jobs:write", "profile:read"])
    assert row.scopes == "profile:read jobs:write"


def test_create_refuses_without_access(db, account) -> None:
    account.mcp_access = False
    db.commit()
    with pytest.raises(HTTPException) as e:
        create_token(TokenCreate(name="x"), _request(), account=account, db=db)
    assert e.value.status_code == 403
    assert list_connected_apps(account=account, db=db).available is False


def test_create_and_revoke_are_audited_and_capped(db, account) -> None:
    created = create_token(TokenCreate(name="Laptop"), _request(), account=account, db=db)
    assert created.token.startswith("clm_")
    listed = list_connected_apps(account=account, db=db)
    assert listed.available is True
    assert [t.id for t in listed.tokens] == [created.id]
    assert not hasattr(listed.tokens[0], "token")

    revoke_token(created.id, _request(), account=account, db=db)
    assert list_connected_apps(account=account, db=db).tokens == []
    types = db.execute(
        select(AuthEvent.event_type).where(AuthEvent.account_id == account.id)
        .order_by(AuthEvent.created_at)
    ).scalars().all()
    assert types == ["mcp_token_created", "mcp_token_revoked"]

    for i in range(mcp_auth.MAX_ACTIVE_TOKENS):
        create_token(TokenCreate(name=f"t{i}"), _request(), account=account, db=db)
    with pytest.raises(HTTPException) as e:
        create_token(TokenCreate(name="one too many"), _request(), account=account, db=db)
    assert e.value.status_code == 409


def test_revoke_of_someone_elses_token_is_404(db, account) -> None:
    other = Account(email=f"mcp-other-{uuid4().hex[:10]}@example.test", mcp_access=True)
    db.add(other)
    db.commit()
    try:
        row, _ = _issue(db, other)
        with pytest.raises(HTTPException) as e:
            revoke_token(row.id, _request(), account=account, db=db)
        assert e.value.status_code == 404
    finally:
        db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(other.id)})
        db.commit()


def test_retention_sweeps_tokens_revoked_over_90_days_ago(db, account) -> None:
    old, _ = _issue(db, account, name="old")
    recent, _ = _issue(db, account, name="recent")
    live, _ = _issue(db, account, name="live")
    long_ago = datetime.now(UTC) - timedelta(days=91)
    db.execute(
        text("UPDATE mcp_tokens SET created_at = :t, revoked_at = :t WHERE id = :id"),
        {"t": long_ago, "id": str(old.id)},
    )
    recent.revoked_at = datetime.now(UTC)
    db.commit()
    counts = retention.sweep(db)
    assert counts["revoked_mcp_tokens_deleted"] >= 1
    left = set(db.execute(
        select(MCPToken.name).where(MCPToken.account_id == account.id)
    ).scalars())
    assert left == {"recent", "live"}
