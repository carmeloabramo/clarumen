"""Real-Postgres tests for the A4 sign-in changes (migration 0208).

- the browser that asked for a link is signed in directly; any other browser
  gets 409 `confirm_sign_in` with a masked address and the token survives
  until it confirms;
- a cookie for another session is revoked when replaced;
- /auth/request answers {"ok": true} whatever the invite state, mails the
  reason instead, and redeems the invite only at /auth/verify;
- an unauthenticated request no longer changes an existing account's language.
"""
from __future__ import annotations

import random
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.invite_code import InviteCode
from app.models.platform import PlatformConfig
from app.services import invites, mailer
from app.services.session import COOKIE_NAME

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
    sent: dict[str, list] = {"links": [], "invite_required": []}
    monkeypatch.setattr(
        mailer, "send_magic_link",
        lambda email, token, base_url, language="en": sent["links"].append((email, token)),
    )
    monkeypatch.setattr(
        mailer, "send_invite_required",
        lambda email, base_url, language="en": sent["invite_required"].append(email),
    )
    return sent


@pytest.fixture()
def invites_on(db):
    cfg = db.get(PlatformConfig, 1)
    before = cfg.invites_required
    cfg.invites_required = True
    db.commit()
    yield
    cfg = db.get(PlatformConfig, 1)
    cfg.invites_required = before
    db.commit()


def _browser() -> TestClient:
    # Fresh IP per browser so the per-IP request cap never interferes.
    ip = f"198.51.100.{random.randint(1, 254)}"
    return TestClient(app, client=(ip, 50000))


def _email() -> str:
    return f"a4-{uuid4().hex[:10]}@example.com"


def test_same_browser_signs_in_directly(db, outbox) -> None:
    email = _email()
    b = _browser()
    assert b.post("/api/auth/request", json={"email": email}).json() == {"ok": True}
    token = outbox["links"][-1][1]
    r = b.post("/api/auth/verify", json={"token": token})
    assert r.status_code == 200, r.text
    assert r.cookies.get(COOKIE_NAME)


def test_other_browser_must_confirm_and_token_survives(db, outbox) -> None:
    email = _email()
    _browser().post("/api/auth/request", json={"email": email})
    token = outbox["links"][-1][1]

    other = _browser()
    r = other.post("/api/auth/verify", json={"token": token})
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "confirm_sign_in"
    assert detail["email_hint"] == f"a***@{email.split('@')[1]}"
    assert not r.cookies.get(COOKIE_NAME)

    r = other.post("/api/auth/verify", json={"token": token, "confirm": True})
    assert r.status_code == 200, r.text
    # Spent now.
    assert other.post("/api/auth/verify", json={"token": token, "confirm": True}).status_code == 400


def test_replaced_session_is_revoked(db, outbox) -> None:
    b = _browser()
    first, second = _email(), _email()
    b.post("/api/auth/request", json={"email": first})
    b.post("/api/auth/verify", json={"token": outbox["links"][-1][1]})
    old_cookie = b.cookies.get(COOKIE_NAME)
    assert old_cookie

    b.post("/api/auth/request", json={"email": second})
    r = b.post("/api/auth/verify", json={"token": outbox["links"][-1][1]})
    assert r.status_code == 200

    acct = db.query(Account).filter(Account.email == first).one()
    rows = db.query(AuthSession).filter(AuthSession.account_id == acct.id).all()
    assert rows and all(s.revoked_at is not None for s in rows)


def test_request_is_uniform_and_invite_redeemed_at_verify(db, outbox, invites_on) -> None:
    b = _browser()
    # No code: same answer, no link, an explanatory email, no account.
    email = _email()
    assert b.post("/api/auth/request", json={"email": email}).json() == {"ok": True}
    assert outbox["invite_required"] == [email]
    assert not outbox["links"]
    assert db.query(Account).filter(Account.email == email).first() is None

    # Bad code: same answer again.
    r = b.post("/api/auth/request", json={"email": email, "invite_code": "nope"})
    assert r.status_code == 200 and r.json() == {"ok": True}

    # Good code: the link is sent, the code is NOT used yet.
    row, raw = invites.mint(db, label="a4-it", max_uses=1)
    db.commit()
    code_id = row.id
    email2 = _email()
    b.post("/api/auth/request", json={"email": email2, "invite_code": raw})
    db.expire_all()
    assert db.get(InviteCode, code_id).uses == 0
    token = outbox["links"][-1][1]

    # Re-requesting without the code must not slip past the gate.
    b2 = _browser()
    b2.post("/api/auth/request", json={"email": email2})
    assert outbox["invite_required"][-1] == email2

    r = b.post("/api/auth/verify", json={"token": token})
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(InviteCode, code_id).uses == 1
    acct = db.query(Account).filter(Account.email == email2).one()
    assert acct.invite_code_id == code_id


def test_exhausted_invite_fails_at_verify(db, outbox, invites_on) -> None:
    row, raw = invites.mint(db, label="a4-race", max_uses=1)
    db.commit()
    b1, b2 = _browser(), _browser()
    e1, e2 = _email(), _email()
    b1.post("/api/auth/request", json={"email": e1, "invite_code": raw})
    t1 = outbox["links"][-1][1]
    b2.post("/api/auth/request", json={"email": e2, "invite_code": raw})
    t2 = outbox["links"][-1][1]

    assert b1.post("/api/auth/verify", json={"token": t1}).status_code == 200
    r = b2.post("/api/auth/verify", json={"token": t2})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "invite_invalid"


def test_request_does_not_change_existing_language(db, outbox) -> None:
    email = _email()
    db.add(Account(email=email, interface_language="it", cv_language="it"))
    db.commit()
    _browser().post(
        "/api/auth/request",
        json={"email": email, "interface_language": "fr", "cv_language": "fr"},
    )
    db.expire_all()
    acct = db.query(Account).filter(Account.email == email).one()
    assert (acct.interface_language, acct.cv_language) == ("it", "it")
