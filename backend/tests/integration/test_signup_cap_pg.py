"""Real-Postgres tests for the invite-only beta (migration 0209).

- once `signup_cap` verified accounts exist, /auth/request still answers
  {"ok": true} but mails "the beta is full" instead of a link;
- a link requested while a seat was free is refused at /auth/verify if the
  cap filled up meanwhile, and the invite code is NOT spent;
- existing accounts keep signing in when the cap is reached;
- a code minted with `grants_full_access` makes the new account billing_exempt.
"""
from __future__ import annotations

import random
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models.account import Account
from app.models.invite_code import InviteCode
from app.models.platform import PlatformConfig
from app.services import invites, mailer, signup_cap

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
def outbox(monkeypatch):
    sent: dict[str, list] = {"links": [], "invite_required": [], "closed": []}
    monkeypatch.setattr(
        mailer, "send_magic_link",
        lambda email, token, base_url, language="en": sent["links"].append((email, token)),
    )
    monkeypatch.setattr(
        mailer, "send_invite_required",
        lambda email, base_url, language="en": sent["invite_required"].append(email),
    )
    monkeypatch.setattr(
        mailer, "send_signups_closed",
        lambda email, language="en": sent["closed"].append(email),
    )
    return sent


@pytest.fixture()
def platform(db):
    """Restore invites_required + signup_cap after each test."""
    cfg = db.get(PlatformConfig, 1)
    before = (cfg.invites_required, cfg.signup_cap)
    yield cfg
    cfg = db.get(PlatformConfig, 1)
    cfg.invites_required, cfg.signup_cap = before
    db.commit()


def _set(db, *, cap: int | None = None, invites_required: bool | None = None) -> None:
    cfg = db.get(PlatformConfig, 1)
    if cap is not None:
        cfg.signup_cap = cap
    if invites_required is not None:
        cfg.invites_required = invites_required
    db.commit()


def _browser() -> TestClient:
    ip = f"203.0.113.{random.randint(1, 254)}"
    return TestClient(app, client=(ip, 50000))


def _email() -> str:
    return f"cap-{uuid4().hex[:10]}@example.com"


def _sign_up(outbox, email: str, invite: str | None = None):
    b = _browser()
    body = {"email": email}
    if invite:
        body["invite_code"] = invite
    assert b.post("/api/auth/request", json=body).json() == {"ok": True}
    token = outbox["links"][-1][1]
    return b, b.post("/api/auth/verify", json={"token": token})


def test_request_refused_by_email_when_full(db, outbox, platform) -> None:
    _set(db, cap=0)
    assert _sign_up(outbox, _email())[1].status_code == 200  # at least one seat taken
    _set(db, cap=signup_cap.signed_up(db))  # full right now
    outbox["links"].clear()
    b = _browser()
    email = _email()
    assert b.post("/api/auth/request", json={"email": email}).json() == {"ok": True}
    assert outbox["closed"] == [email]
    assert not outbox["links"]
    assert db.query(Account).filter(Account.email == email).first() is None


def test_existing_accounts_still_sign_in_when_full(db, outbox, platform) -> None:
    email = _email()
    _set(db, cap=0)
    _, r = _sign_up(outbox, email)
    assert r.status_code == 200, r.text

    _set(db, cap=signup_cap.signed_up(db))
    _, r = _sign_up(outbox, email)
    assert r.status_code == 200, r.text
    assert not outbox["closed"]


def test_verify_holds_the_cap_and_keeps_the_code(db, outbox, platform) -> None:
    code, raw = invites.mint(db, label="cap test", max_uses=5)
    db.commit()
    _set(db, cap=signup_cap.signed_up(db) + 1, invites_required=True)

    # Two people ask for links while one seat is left.
    b1, b2 = _browser(), _browser()
    e1, e2 = _email(), _email()
    b1.post("/api/auth/request", json={"email": e1, "invite_code": raw})
    t1 = outbox["links"][-1][1]
    b2.post("/api/auth/request", json={"email": e2, "invite_code": raw})
    t2 = outbox["links"][-1][1]

    assert b1.post("/api/auth/verify", json={"token": t1}).status_code == 200
    r = b2.post("/api/auth/verify", json={"token": t2})
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "signups_closed"

    db.expire_all()
    assert db.get(InviteCode, code.id).uses == 1  # the refused sign-in spent nothing
    acct = db.query(Account).filter(Account.email == e2).one()
    assert acct.first_verified_at is None


def test_full_access_code_marks_account_exempt(db, outbox, platform) -> None:
    _set(db, cap=0, invites_required=True)
    _, beta_raw = invites.mint(db, label="beta tester", grants_full_access=True)
    _, plain_raw = invites.mint(db, label="plain")
    db.commit()

    beta, plain = _email(), _email()
    assert _sign_up(outbox, beta, beta_raw)[1].status_code == 200
    assert _sign_up(outbox, plain, plain_raw)[1].status_code == 200

    db.expire_all()
    assert db.query(Account).filter(Account.email == beta).one().billing_exempt is True
    assert db.query(Account).filter(Account.email == plain).one().billing_exempt is False
