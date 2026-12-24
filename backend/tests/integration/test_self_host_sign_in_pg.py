"""Real-Postgres tests for self-hosted sign-in (migration 0297).

- /auth/methods reflects the settings;
- password sign-in works for an existing account only, with one error for
  every failure, and never for a demo account;
- setting a password needs the current one, or a recent session;
- Google sign-in links by verified email, then by subject id, and never
  creates an account;
- MAGIC_LINK_ENABLED=false refuses /auth/request;
- the CLI creates an admin and closes sign-ups.
"""
from __future__ import annotations

import base64
import json
import random
import time
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import cli
from app.api import auth_local
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models.account import Account
from app.models.platform import PlatformConfig
from app.services import passwords
from app.services.session import COOKIE_NAME

pytestmark = pytest.mark.pg_integration

PW = "a long enough password"


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def pw_on(monkeypatch):
    monkeypatch.setattr(settings, "password_login_enabled", True)


@pytest.fixture()
def google_on(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "google_client_secret", "secret")
    monkeypatch.setattr(settings, "base_url", "https://clarumen.test")


def _browser() -> TestClient:
    ip = f"203.0.113.{random.randint(1, 254)}"
    return TestClient(app, client=(ip, 50000), base_url="https://testserver")


def _account(db, *, password: str | None = PW, **kw) -> Account:
    a = Account(
        email=f"sh-{uuid4().hex[:10]}@example.com",
        password_hash=passwords.hash_password(password) if password else None,
        **kw,
    )
    db.add(a)
    db.commit()
    return a


def test_methods_reflect_settings(pw_on, monkeypatch) -> None:
    monkeypatch.setattr(settings, "magic_link_enabled", False)
    r = _browser().get("/api/auth/methods")
    assert r.json() == {"magic_link": False, "password": True, "google": False}


def test_password_login_disabled_by_default(db) -> None:
    a = _account(db)
    r = _browser().post("/api/auth/password/login", json={"email": a.email, "password": PW})
    assert r.status_code == 404


def test_password_login_signs_in(db, pw_on) -> None:
    a = _account(db)
    b = _browser()
    r = b.post("/api/auth/password/login", json={"email": a.email.upper(), "password": PW})
    assert r.status_code == 200, r.text
    assert r.json()["is_new_account"] is True
    assert b.cookies.get(COOKIE_NAME)
    assert b.get("/api/auth/me").status_code == 200
    db.refresh(a)
    assert a.first_verified_at is not None


@pytest.mark.parametrize("case", ["wrong", "unknown", "no_password", "demo"])
def test_password_login_failures_look_the_same(db, pw_on, case) -> None:
    if case == "unknown":
        email, pw = f"nobody-{uuid4().hex[:8]}@example.com", PW
    elif case == "no_password":
        email, pw = _account(db, password=None).email, PW
    elif case == "demo":
        email, pw = _account(db, is_demo=True).email, PW
    else:
        email, pw = _account(db).email, "not the password"
    r = _browser().post("/api/auth/password/login", json={"email": email, "password": pw})
    assert r.status_code == 401
    assert r.json()["detail"] == "Wrong email or password."


def test_set_password_requires_current(db, pw_on) -> None:
    a = _account(db)
    b = _browser()
    b.post("/api/auth/password/login", json={"email": a.email, "password": PW})
    r = b.post("/api/auth/password", json={"new_password": "another long password"})
    assert r.status_code == 400
    r = b.post(
        "/api/auth/password",
        json={"new_password": "another long password", "current_password": PW},
    )
    assert r.status_code == 200, r.text
    db.refresh(a)
    assert passwords.verify_password("another long password", a.password_hash)


def test_set_first_password_with_recent_session(db, pw_on, google_on, monkeypatch) -> None:
    a = _account(db, password=None)
    b = _browser()
    _google_sign_in(b, monkeypatch, email=a.email, sub=f"g-{uuid4().hex}")
    r = b.post("/api/auth/password", json={"new_password": "short"})
    assert r.status_code == 400
    r = b.post("/api/auth/password", json={"new_password": PW})
    assert r.status_code == 200, r.text


def _fake_token_endpoint(monkeypatch, claims: dict) -> None:
    def fake_post(url, data, timeout):
        assert url == auth_local.GOOGLE_TOKEN_URL
        assert data["code_verifier"]
        payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
        return httpx.Response(
            200, json={"id_token": f"h.{payload}.s"}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(auth_local.httpx, "post", fake_post)


def _google_sign_in(b: TestClient, monkeypatch, *, email: str, sub: str, verified=True):
    start = b.get("/api/auth/google/start", follow_redirects=False)
    assert start.status_code == 302
    q = parse_qs(urlparse(start.headers["location"]).query)
    assert q["redirect_uri"] == ["https://clarumen.test/api/auth/google/callback"]
    assert q["code_challenge_method"] == ["S256"]
    _fake_token_endpoint(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "aud": "cid.apps.googleusercontent.com",
            "exp": time.time() + 300,
            "nonce": q["nonce"][0],
            "email_verified": verified,
            "sub": sub,
            "email": email,
        },
    )
    return b.get(
        "/api/auth/google/callback",
        params={"code": "c", "state": q["state"][0]},
        follow_redirects=False,
    )


def test_google_links_by_email_then_by_sub(db, google_on, monkeypatch) -> None:
    a = _account(db, password=None)
    sub = f"g-{uuid4().hex}"
    b = _browser()
    r = _google_sign_in(b, monkeypatch, email=a.email, sub=sub)
    assert r.status_code == 302
    assert r.headers["location"].startswith("https://clarumen.test/auth/done")
    assert b.cookies.get(COOKIE_NAME)
    db.refresh(a)
    assert a.google_sub == sub
    # Later sign-ins match on the subject id, even with another address.
    r = _google_sign_in(_browser(), monkeypatch, email="changed@example.com", sub=sub)
    assert r.headers["location"] == "https://clarumen.test/auth/done"


def test_google_never_creates_an_account(db, google_on, monkeypatch) -> None:
    email = f"stranger-{uuid4().hex[:8]}@example.com"
    r = _google_sign_in(_browser(), monkeypatch, email=email, sub=f"g-{uuid4().hex}")
    assert r.headers["location"] == "https://clarumen.test/login?sso_error=no_account"
    assert db.query(Account).filter(Account.email == email).count() == 0


def test_google_unverified_email_refused(db, google_on, monkeypatch) -> None:
    a = _account(db, password=None)
    r = _google_sign_in(_browser(), monkeypatch, email=a.email, sub="x", verified=False)
    assert r.headers["location"].endswith("sso_error=failed")


def test_google_state_mismatch_refused(db, google_on) -> None:
    b = _browser()
    b.get("/api/auth/google/start", follow_redirects=False)
    r = b.get("/api/auth/google/callback", params={"code": "c", "state": "forged"},
              follow_redirects=False)
    assert r.headers["location"].endswith("sso_error=expired")


def test_magic_link_can_be_switched_off(monkeypatch) -> None:
    monkeypatch.setattr(settings, "magic_link_enabled", False)
    r = _browser().post("/api/auth/request", json={"email": "x@example.com"})
    assert r.status_code == 404


def test_cli_create_admin_and_single_user(db, monkeypatch) -> None:
    email = f"owner-{uuid4().hex[:8]}@example.com"
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(PW + "\n"))
    cli.main(["create-admin", email, "--name", "Owner", "--password-stdin"])
    a = db.query(Account).filter(Account.email == email).one()
    assert a.is_admin and a.billing_exempt and a.mcp_access
    assert passwords.verify_password(PW, a.password_hash)

    cfg = db.get(PlatformConfig, 1)
    before = (cfg.invites_required, cfg.signup_cap, cfg.mcp_enabled)
    try:
        cli.main(["single-user"])
        db.expire_all()
        cfg = db.get(PlatformConfig, 1)
        assert cfg.invites_required is True and cfg.signup_cap >= 1 and cfg.mcp_enabled
    finally:
        cfg.invites_required, cfg.signup_cap, cfg.mcp_enabled = before
        db.commit()
