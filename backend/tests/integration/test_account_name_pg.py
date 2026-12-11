"""Real-Postgres tests for accounts without a name.

- PATCH /accounts/me won't let a blank first name clear an existing one, but a
  blank first name on a nameless account is a no-op so the rest still saves;
- Admin -> Accounts carries first_verified_at, and the PATCH response does too.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from starlette.requests import Request

from app.api.accounts import AccountUpdate, update_me
from app.api.admin import AdminAccountUpdate, list_accounts, update_account
from app.db import SessionLocal
from app.models.account import Account

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture()
def accounts(db):
    tag = uuid4().hex[:10]
    admin = Account(email=f"name-admin-{tag}@example.test", is_admin=True)
    named = Account(
        email=f"name-named-{tag}@example.test", first_name="Ada", last_name="Lovelace",
        name="Ada Lovelace", first_verified_at=datetime.now(UTC),
    )
    nameless = Account(email=f"name-none-{tag}@example.test")
    db.add_all([admin, named, nameless])
    db.commit()
    yield admin, named, nameless
    for a in (admin, named, nameless):
        db.execute(text("DELETE FROM auth_events WHERE account_id = :id"), {"id": str(a.id)})
        db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def test_blank_first_name_cannot_clear_an_existing_one(db, accounts) -> None:
    _, named, _ = accounts
    with pytest.raises(HTTPException) as exc:
        update_me(AccountUpdate(first_name="   "), aid=named.id, db=db)
    assert exc.value.status_code == 422
    db.rollback()
    db.refresh(named)
    assert named.first_name == "Ada" and named.name == "Ada Lovelace"


def test_blank_first_name_on_nameless_account_still_saves_the_rest(db, accounts) -> None:
    _, _, nameless = accounts
    out = update_me(AccountUpdate(first_name="", phone="+39 123"), aid=nameless.id, db=db)
    assert out.first_name is None and out.name == ""
    assert out.phone == "+39 123"


def test_setting_a_name_derives_the_full_name(db, accounts) -> None:
    _, _, nameless = accounts
    out = update_me(AccountUpdate(first_name=" Grace ", last_name="Hopper"), aid=nameless.id, db=db)
    assert out.name == "Grace Hopper"


def test_admin_list_and_patch_carry_first_verified_at(db, accounts) -> None:
    admin, named, nameless = accounts
    rows = {r.id: r for r in list_accounts(admin.id, db=db)}
    assert rows[named.id].first_verified_at is not None
    assert rows[nameless.id].first_verified_at is None
    req = Request({
        "type": "http", "method": "PATCH", "path": "/admin/accounts",
        "headers": [(b"user-agent", b"pytest")], "client": ("127.0.0.1", 1),
    })
    out = update_account(named.id, AdminAccountUpdate(billing_exempt=True), req, admin=admin, db=db)
    assert out.first_verified_at is not None
