"""Real-Postgres tests for the OAuth 2.1 server in front of /mcp (migration 0293).

Runs the whole flow the way claude.ai would: discovery, registration, the
authorize redirect, the consent decision (as the signed-in user), the PKCE
code exchange, calls to /mcp with the access token, refresh rotation with
reuse detection, revocation, and the access checks that personal tokens have.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.api.deps import current_account
from app.db import SessionLocal
from app.main import app
from app.models.account import Account
from app.models.mcp_tool_call import MCPToolCall
from app.models.oauth import OAuthClient, OAuthCode, OAuthGrant, OAuthToken
from app.models.platform import PlatformConfig
from app.services import retention

pytestmark = pytest.mark.pg_integration

REDIRECT = "https://claude.ai/api/mcp/auth_callback"
PROTO = "2025-06-18"


@pytest.fixture(autouse=True)
def _no_registration_cap(monkeypatch):
    import app.api.oauth as oauth_api

    monkeypatch.setattr(oauth_api, "REGISTRATIONS_PER_HOUR_PER_IP", 10_000)
    monkeypatch.setattr(oauth_api, "TOKEN_CALLS_PER_MINUTE_PER_CLIENT", 10_000)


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
        s.execute(text("DELETE FROM oauth_clients WHERE client_name LIKE 'oauth-test%'"))
        s.commit()
        s.close()


@pytest.fixture()
def account(db):
    acct = Account(email=f"oauth-{uuid4().hex[:10]}@example.test", mcp_access=True)
    db.add(acct)
    db.commit()
    yield acct
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(acct.id)})
    db.commit()


@pytest.fixture()
def client(account):
    app.dependency_overrides[current_account] = lambda: account
    try:
        with TestClient(app, client=("127.0.0.1", 50000)) as c:
            yield c
    finally:
        app.dependency_overrides.pop(current_account, None)


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _register(client, **meta) -> dict:
    body = {
        "client_name": "oauth-test Claude",
        "redirect_uris": [REDIRECT],
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        **meta,
    }
    r = client.post("/oauth/register", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _params(client_id: str, challenge: str, **extra) -> dict[str, str]:
    return {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "xyz",
        **extra,
    }


def _approve(client, params: dict[str, str]) -> str:
    r = client.post("/api/oauth/authorize", json={"params": params, "approve": True})
    assert r.status_code == 200, r.text
    q = parse_qs(urlsplit(r.json()["redirect_to"]).query)
    assert q["state"] == ["xyz"] and q["iss"] == ["http://testserver"]
    return q["code"][0]


def _connect(client, scope: str | None = None) -> tuple[dict, dict]:
    reg = _register(client)
    verifier, challenge = _pkce()
    extra = {"scope": scope} if scope else {}
    code = _approve(client, _params(reg["client_id"], challenge, **extra))
    r = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "client_id": reg["client_id"], "code_verifier": verifier,
        },
    )
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return reg, r.json()


def _mcp(client, token: str, tool: str, **arguments):
    r = client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "mcp-protocol-version": PROTO,
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": tool, "arguments": arguments}},
    )
    return r


def test_discovery_documents(client) -> None:
    r = client.get("/.well-known/oauth-protected-resource/mcp")
    assert r.json()["resource"] == "http://testserver/mcp"
    assert r.json()["authorization_servers"] == ["http://testserver"]
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["code_challenge_methods_supported"] == ["S256"]
    assert meta["registration_endpoint"] == "http://testserver/oauth/register"
    r = client.post("/mcp", headers={"Accept": "application/json"}, json={})
    assert r.status_code == 401
    assert (
        'resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp"'
        in r.headers["www-authenticate"]
    )


@pytest.mark.parametrize(
    "uris",
    [
        [],
        ["http://evil.example/cb"],
        ["https://x.example/cb#frag"],
        ["javascript:alert(1)"],
        # Python reads these hosts as claude.ai; a browser does not.
        ["https://evil.example\\@claude.ai/cb"],
        ["https://evil.example\\.claude.ai/cb"],
        ["https://user@claude.ai/cb"],
        ["https://claude.ai%2f@evil.example/cb"],
        ["https://claude.ai\t/cb"],
        ["https://claude.ai /cb"],
    ],
)
def test_registration_rejects_bad_redirect_uris(client, uris) -> None:
    r = client.post("/oauth/register", json={"client_name": "oauth-test", "redirect_uris": uris})
    assert r.status_code == 400 and r.json()["error"] == "invalid_redirect_uri"


def test_registration_hashes_secrets_and_allows_loopback(client, db) -> None:
    reg = _register(
        client, token_endpoint_auth_method="client_secret_post",
        redirect_uris=["http://127.0.0.1:33418/callback"],
    )
    assert reg["client_secret"].startswith("clms_")
    row = db.execute(
        select(OAuthClient).where(OAuthClient.client_id == reg["client_id"])
    ).scalar_one()
    assert row.client_secret_hash and reg["client_secret"] not in row.client_secret_hash


def test_authorize_redirect_rules(client) -> None:
    reg = _register(client)
    _, challenge = _pkce()
    ok = client.get(
        "/oauth/authorize", params=_params(reg["client_id"], challenge), follow_redirects=False
    )
    assert ok.status_code == 302
    assert ok.headers["location"].startswith("http://localhost:8080/oauth/authorize?")

    unknown = client.get(
        "/oauth/authorize", params=_params("clmc_nope", challenge), follow_redirects=False
    )
    assert unknown.status_code == 400

    wrong_uri = client.get(
        "/oauth/authorize",
        params=_params(reg["client_id"], challenge, redirect_uri="https://evil.example/cb"),
        follow_redirects=False,
    )
    assert wrong_uri.status_code == 400  # never redirect to an unregistered address

    plain = client.get(
        "/oauth/authorize",
        params=_params(reg["client_id"], challenge, code_challenge_method="plain"),
        follow_redirects=False,
    )
    assert plain.status_code == 302
    q = parse_qs(urlsplit(plain.headers["location"]).query)
    assert q["error"] == ["invalid_request"] and q["state"] == ["xyz"]


def test_consent_preview_names_only_verified_hosts(client) -> None:
    reg = _register(client, client_name="oauth-test Totally Claude")
    _, challenge = _pkce()
    r = client.post(
        "/api/oauth/authorize/preview",
        json={"params": _params(reg["client_id"], challenge), "approve": False},
    )
    body = r.json()
    assert body["app_name"] == "Claude" and body["verified"] is True
    assert body["redirect_host"] == "claude.ai" and body["available"] is True
    assert body["daily_job_cap"] >= 0

    other = _register(
        client, client_name="oauth-test Claude", redirect_uris=["https://claude.evil.example/cb"]
    )
    r = client.post(
        "/api/oauth/authorize/preview",
        json={
            "params": _params(other["client_id"], challenge,
                              redirect_uri="https://claude.evil.example/cb"),
            "approve": False,
        },
    )
    assert r.json()["verified"] is False and r.json()["app_name"] == "oauth-test Claude"


def test_deny_sends_access_denied(client) -> None:
    reg = _register(client)
    _, challenge = _pkce()
    r = client.post(
        "/api/oauth/authorize",
        json={"params": _params(reg["client_id"], challenge), "approve": False},
    )
    q = parse_qs(urlsplit(r.json()["redirect_to"]).query)
    assert q["error"] == ["access_denied"] and "code" not in q


def test_full_flow_reaches_mcp_and_is_audited(client, db, account) -> None:
    _, tokens = _connect(client)
    assert tokens["access_token"].startswith("clma_")
    assert tokens["scope"] == "profile:read profile:write jobs:read jobs:write"
    r = _mcp(client, tokens["access_token"], "list_jobs")
    assert r.status_code == 200 and not r.json()["result"].get("isError")
    db.expire_all()
    call = db.execute(
        select(MCPToolCall).where(MCPToolCall.account_id == account.id)
    ).scalar_one()
    assert call.grant_id is not None and call.token_id is None and call.ok

    apps = client.get("/api/connected-apps").json()["oauth_apps"]
    assert [(a["app_name"], a["verified"]) for a in apps] == [("Claude", True)]


def test_scopes_from_consent_are_enforced(client) -> None:
    _, tokens = _connect(client, scope="profile:read")
    assert tokens["scope"] == "profile:read"
    r = _mcp(client, tokens["access_token"], "add_job", job_text="x" * 40)
    assert r.json()["result"]["isError"] is True
    assert "jobs:write" in r.json()["result"]["content"][0]["text"]


def test_wrong_verifier_and_replayed_code_fail(client, db) -> None:
    reg = _register(client)
    verifier, challenge = _pkce()
    code = _approve(client, _params(reg["client_id"], challenge))
    form = {"grant_type": "authorization_code", "code": code, "client_id": reg["client_id"],
            "redirect_uri": REDIRECT}
    bad = client.post("/oauth/token", data={**form, "code_verifier": _pkce()[0]})
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_grant"
    # The failed attempt spent the code.
    again = client.post("/oauth/token", data={**form, "code_verifier": verifier})
    assert again.status_code == 400

    code2 = _approve(client, _params(reg["client_id"], challenge))
    first = client.post(
        "/oauth/token", data={**form, "code": code2, "code_verifier": verifier}
    ).json()
    replay = client.post("/oauth/token", data={**form, "code": code2, "code_verifier": verifier})
    assert replay.status_code == 400
    # Replay revoked what the code produced.
    assert _mcp(client, first["access_token"], "list_jobs").status_code == 401


def test_expired_code_fails(client, db) -> None:
    reg = _register(client)
    verifier, challenge = _pkce()
    code = _approve(client, _params(reg["client_id"], challenge))
    db.execute(
        text("UPDATE oauth_codes SET expires_at = now() - interval '1 minute' "
             "WHERE client_pk = (SELECT id FROM oauth_clients WHERE client_id = :c)"),
        {"c": reg["client_id"]},
    )
    db.commit()
    r = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": reg["client_id"],
        "code_verifier": verifier,
    })
    assert r.status_code == 400


def test_refresh_rotates_and_reuse_revokes_the_grant(client) -> None:
    reg, tokens = _connect(client)
    form = {"grant_type": "refresh_token", "client_id": reg["client_id"]}
    new = client.post("/oauth/token", data={**form, "refresh_token": tokens["refresh_token"]})
    assert new.status_code == 200
    fresh = new.json()
    assert fresh["refresh_token"] != tokens["refresh_token"]
    assert _mcp(client, fresh["access_token"], "list_jobs").status_code == 200

    reuse = client.post("/oauth/token", data={**form, "refresh_token": tokens["refresh_token"]})
    assert reuse.status_code == 400
    assert _mcp(client, fresh["access_token"], "list_jobs").status_code == 401
    dead = client.post("/oauth/token", data={**form, "refresh_token": fresh["refresh_token"]})
    assert dead.status_code == 400


def test_refresh_needs_the_same_client(client) -> None:
    _, tokens = _connect(client)
    other = _register(client)
    r = client.post("/oauth/token", data={
        "grant_type": "refresh_token", "client_id": other["client_id"],
        "refresh_token": tokens["refresh_token"],
    })
    assert r.status_code == 400


def test_confidential_client_must_authenticate(client) -> None:
    reg = _register(client, token_endpoint_auth_method="client_secret_basic")
    verifier, challenge = _pkce()
    code = _approve(client, _params(reg["client_id"], challenge))
    form = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier}
    r = client.post("/oauth/token", data={**form, "client_id": reg["client_id"]})
    assert r.status_code == 401 and r.json()["error"] == "invalid_client"
    basic = base64.b64encode(f"{reg['client_id']}:{reg['client_secret']}".encode()).decode()
    r = client.post("/oauth/token", data=form, headers={"Authorization": f"Basic {basic}"})
    assert r.status_code == 200, r.text


def test_revocation_endpoint(client) -> None:
    reg, tokens = _connect(client)
    r = client.post("/oauth/revoke",
                    data={"client_id": reg["client_id"], "token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert _mcp(client, tokens["access_token"], "list_jobs").status_code == 401
    assert client.get("/api/connected-apps").json()["oauth_apps"] == []


def test_access_follows_the_mcp_box(client, db, account) -> None:
    _, tokens = _connect(client)
    db.get(Account, account.id).mcp_access = False
    db.commit()
    assert _mcp(client, tokens["access_token"], "list_jobs").status_code == 401

    reg = _register(client)
    _, challenge = _pkce()
    preview = client.post(
        "/api/oauth/authorize/preview",
        json={"params": _params(reg["client_id"], challenge), "approve": False},
    )
    assert preview.json()["available"] is False
    r = client.post(
        "/api/oauth/authorize",
        json={"params": _params(reg["client_id"], challenge), "approve": True},
    )
    assert r.status_code == 403

    db.get(Account, account.id).mcp_access = True
    db.commit()
    assert _mcp(client, tokens["access_token"], "list_jobs").status_code == 200


def test_disconnect_from_settings(client, db, account) -> None:
    _, tokens = _connect(client)
    grant_id = client.get("/api/connected-apps").json()["oauth_apps"][0]["id"]
    assert client.delete(f"/api/oauth/apps/{grant_id}").status_code == 204
    assert _mcp(client, tokens["access_token"], "list_jobs").status_code == 401
    assert client.delete(f"/api/oauth/apps/{grant_id}").status_code == 404
    events = db.execute(
        text("SELECT event_type FROM auth_events WHERE account_id = :a ORDER BY created_at"),
        {"a": str(account.id)},
    ).scalars().all()
    assert events == ["oauth_app_approved", "oauth_token_issued", "oauth_app_disconnected"]


def test_only_hashes_are_stored(client, db) -> None:
    _, tokens = _connect(client)
    stored = json.dumps(
        [r.token_hash for r in db.execute(select(OAuthToken)).scalars()]
        + [r.code_hash for r in db.execute(select(OAuthCode)).scalars()]
    )
    assert tokens["access_token"] not in stored and tokens["refresh_token"] not in stored


def test_retention_sweeps_dead_rows(client, db, account) -> None:
    reg, tokens = _connect(client)
    db.execute(text("UPDATE oauth_tokens SET expires_at = now() - interval '2 days'"))
    db.execute(text("UPDATE oauth_codes SET expires_at = now() - interval '2 days'"))
    grant = db.execute(
        select(OAuthGrant).where(OAuthGrant.account_id == account.id)
    ).scalar_one()
    grant.revoked_at = datetime.now(UTC) - timedelta(days=91)
    db.commit()
    counts = retention.sweep(db)
    assert counts["oauth_rows_deleted"] >= 3
    db.expire_all()
    assert db.execute(
        select(OAuthGrant).where(OAuthGrant.account_id == account.id)
    ).scalar_one_or_none() is None


def test_stored_lookalike_redirect_is_never_used(client, db) -> None:
    """A client registered before the stricter check must not get a code."""
    reg = _register(client)
    row = db.execute(
        select(OAuthClient).where(OAuthClient.client_id == reg["client_id"])
    ).scalar_one()
    bad = "https://evil.example\\@claude.ai/cb"
    row.redirect_uris = [bad]
    db.commit()
    _, challenge = _pkce()
    params = _params(reg["client_id"], challenge, redirect_uri=bad)
    r = client.post("/api/oauth/authorize/preview", json={"params": params, "approve": False})
    assert r.status_code == 400
    r = client.post("/api/oauth/authorize", json={"params": params, "approve": True})
    assert r.status_code == 400


def test_token_events_are_audited(client, db, account) -> None:
    reg, tokens = _connect(client)
    form = {"grant_type": "refresh_token", "client_id": reg["client_id"]}
    assert client.post(
        "/oauth/token", data={**form, "refresh_token": tokens["refresh_token"]}
    ).status_code == 200
    assert client.post(
        "/oauth/token", data={**form, "refresh_token": tokens["refresh_token"]}
    ).status_code == 400
    db.expire_all()
    rows = db.execute(
        text(
            "SELECT event_type, meta->>'client_id' FROM auth_events "
            "WHERE account_id = :a AND event_type LIKE 'oauth_%' ORDER BY created_at, id"
        ),
        {"a": str(account.id)},
    ).all()
    kinds = [r[0] for r in rows]
    assert kinds == [
        "oauth_app_approved",
        "oauth_token_issued",
        "oauth_token_refreshed",
        "oauth_refresh_reuse",
    ]
    assert all(r[1] == reg["client_id"] for r in rows)


def test_trailing_dot_mcp_url_works(client) -> None:
    """A connector saved as ".../mcp." (pasted from a sentence) still works."""
    _, challenge = _pkce()
    reg = _register(client)
    params = _params(reg["client_id"], challenge, resource="http://testserver/mcp.")
    r = client.post("/api/oauth/authorize/preview", json={"params": params, "approve": False})
    assert r.status_code == 200, r.text
    assert client.get("/.well-known/oauth-protected-resource/mcp.").status_code == 200
    _, tokens = _connect(client)
    r = client.post(
        "/mcp.",
        headers={
            "Authorization": f"Bearer {tokens['access_token']}",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTO,
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r.status_code == 200, r.text


def test_connection_ends_90_days_after_approval(client, db) -> None:
    reg, tokens = _connect(client)
    grant = db.execute(
        select(OAuthGrant)
        .join(OAuthClient, OAuthClient.id == OAuthGrant.client_pk)
        .where(OAuthClient.client_id == reg["client_id"])
    ).scalar_one()
    grant.created_at = datetime.now(UTC) - timedelta(days=91)
    db.commit()
    r = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token", "client_id": reg["client_id"],
            "refresh_token": tokens["refresh_token"],
        },
    )
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_refresh_token_never_outlives_the_connection(client, db) -> None:
    reg, tokens = _connect(client)
    grant = db.execute(
        select(OAuthGrant)
        .join(OAuthClient, OAuthClient.id == OAuthGrant.client_pk)
        .where(OAuthClient.client_id == reg["client_id"])
    ).scalar_one()
    grant.created_at = datetime.now(UTC) - timedelta(days=80)
    db.commit()
    r = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token", "client_id": reg["client_id"],
            "refresh_token": tokens["refresh_token"],
        },
    )
    assert r.status_code == 200
    db.expire_all()
    newest = db.execute(
        select(OAuthToken)
        .where(
            OAuthToken.grant_id == grant.id,
            OAuthToken.kind == "refresh",
            OAuthToken.rotated_at.is_(None),
        )
    ).scalar_one()
    assert newest.expires_at <= grant.created_at + timedelta(days=90)


def test_refresh_can_narrow_scope(client) -> None:
    reg, tokens = _connect(client)
    r = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token", "client_id": reg["client_id"],
            "refresh_token": tokens["refresh_token"], "scope": "jobs:read",
        },
    )
    assert r.status_code == 200 and r.json()["scope"] == "jobs:read"
    narrowed = r.json()["access_token"]
    assert not _mcp(client, narrowed, "list_jobs").json()["result"].get("isError")
    denied = _mcp(client, narrowed, "get_my_profile").json()["result"]
    assert denied.get("isError")


def test_token_step_must_repeat_redirect_uri(client) -> None:
    other = "https://claude.ai/other_callback"
    reg = _register(client, redirect_uris=[REDIRECT, other])
    verifier, challenge = _pkce()
    code = _approve(client, _params(reg["client_id"], challenge))
    form = {
        "grant_type": "authorization_code", "code": code,
        "client_id": reg["client_id"], "code_verifier": verifier,
    }
    r = client.post("/oauth/token", data=form)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
