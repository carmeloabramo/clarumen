"""OAuth 2.1 authorization server for the MCP endpoint (Phase 1b, PR 8).

Flow, as an MCP client such as claude.ai runs it:

1. ``/mcp`` answers 401 with ``WWW-Authenticate: Bearer resource_metadata=...``.
2. The client reads ``/.well-known/oauth-protected-resource`` and then
   ``/.well-known/oauth-authorization-server``.
3. It registers itself at ``/oauth/register`` (RFC 7591) and gets a client_id.
4. It sends the user to ``/oauth/authorize`` with PKCE (S256 only). The API
   checks the request and forwards the browser to the app's consent screen,
   where a signed-in user allows or cancels (``approve`` / ``deny`` here).
5. The client trades the one-time code at ``/oauth/token`` for an access token
   (1 hour) and a refresh token (30 days, rotated on every use).
6. ``/mcp`` accepts the access token (``resolve_access_token``).

Access still needs ``mcp_auth.may_use_mcp`` (kill switch, the "MCP access"
box, good standing, not demo) at consent time and on every call, exactly like
personal tokens. Only SHA-256 hashes of codes, secrets and tokens are stored.

Nothing here commits; callers own the transaction.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models.account import Account
from app.models.oauth import OAuthClient, OAuthCode, OAuthGrant, OAuthToken
from app.services import mcp_auth

CLIENT_PREFIX = "clmc_"
SECRET_PREFIX = "clms_"
CODE_PREFIX = "clmo_"
ACCESS_PREFIX = "clma_"
REFRESH_PREFIX = "clmr_"

ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=30)
# A connection ends this long after the user last approved it, however often
# it is refreshed; approving again starts a new period (security review
# 2026-12-11, L2).
GRANT_MAX_AGE = timedelta(days=90)
CODE_TTL = timedelta(minutes=5)
LAST_USED_DEBOUNCE = timedelta(seconds=60)

MAX_REDIRECT_URIS = 5
MAX_URI_CHARS = 500
AUTH_METHODS = ("none", "client_secret_post", "client_secret_basic")
GRANT_TYPES = ("authorization_code", "refresh_token")

#: Redirect hosts we can name on the consent screen. Anyone can register a
#: client called "Claude", so the name the screen trusts comes from where the
#: code is sent, never from client_name.
VERIFIED_HOSTS: dict[str, str] = {
    "claude.ai": "Claude",
    "chatgpt.com": "ChatGPT",
    "chat.openai.com": "ChatGPT",
}
_LOOPBACK = frozenset({"localhost", "127.0.0.1", "[::1]", "::1"})
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# A plain DNS name or IPv4 address: letters, digits, dots and hyphens.
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?")
_PKCE_CHARS = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")


class OAuthError(Exception):
    """An RFC 6749 error. ``redirectable`` errors go back to the client's
    redirect URI; the others are shown to the user, because the redirect URI
    itself cannot be trusted."""

    def __init__(self, error: str, description: str, *, status: int = 400):
        super().__init__(description)
        self.error = error
        self.description = description
        self.status = status

    def body(self) -> dict[str, str]:
        return {"error": self.error, "error_description": self.description}


class RedirectableError(OAuthError):
    def __init__(self, req: AuthorizeRequest, error: str, description: str):
        super().__init__(error, description)
        self.req = req


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


# ── URLs ──────────────────────────────────────────────────────────────────────


def issuer(fallback_base: str) -> str:
    """The issuer (the API's public origin). ``fallback_base`` is the request's
    own base URL, used when API_BASE_URL is not set (local, tests)."""
    return (settings.api_base_url or fallback_base).rstrip("/")


def resource_url(iss: str) -> str:
    return f"{iss}/mcp"


def protected_resource_metadata(iss: str) -> dict[str, Any]:
    return {
        "resource": resource_url(iss),
        "authorization_servers": [iss],
        "scopes_supported": list(mcp_auth.SCOPES),
        "bearer_methods_supported": ["header"],
        "resource_name": "Clarumen",
    }


def server_metadata(iss: str) -> dict[str, Any]:
    return {
        "issuer": iss,
        "authorization_endpoint": f"{iss}/oauth/authorize",
        "token_endpoint": f"{iss}/oauth/token",
        "registration_endpoint": f"{iss}/oauth/register",
        "revocation_endpoint": f"{iss}/oauth/revoke",
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": list(GRANT_TYPES),
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": list(AUTH_METHODS),
        "revocation_endpoint_auth_methods_supported": list(AUTH_METHODS),
        "scopes_supported": list(mcp_auth.SCOPES),
        "authorization_response_iss_parameter_supported": True,
    }


# ── Client registration (RFC 7591) ────────────────────────────────────────────


def _valid_redirect_uri(uri: Any) -> bool:
    if not isinstance(uri, str) or not uri or len(uri) > MAX_URI_CHARS:
        return False
    # Python and browsers must agree on the host, or the consent screen can
    # show one host while the browser goes to another. Browsers read "\\" as
    # "/" and strip tabs and newlines; Python does neither. So refuse anything
    # either side could read differently: backslashes, whitespace and control
    # characters anywhere, userinfo, and an escaped or odd-looking authority.
    if "\\" in uri or _CONTROL.search(uri) or any(c.isspace() for c in uri):
        return False
    try:
        parts = urlsplit(uri)
        port = parts.port
    except ValueError:
        return False
    if parts.fragment or not parts.hostname:
        return False
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return False
    host = parts.hostname
    if host == "::1":
        host = "[::1]"
    elif not _HOST.fullmatch(host):
        return False
    expected = host if port is None else f"{host}:{port}"
    if parts.netloc.lower() != expected:
        return False
    if parts.scheme == "https":
        return True
    # Native and desktop clients listen on a loopback port (RFC 8252 7.3).
    return parts.scheme == "http" and parts.hostname in _LOOPBACK


def _clean_name(value: Any) -> str:
    name = _CONTROL.sub("", str(value or "")).strip()[:100]
    return name or "Unnamed app"


def register_client(db: Session, meta: dict[str, Any]) -> tuple[OAuthClient, str | None]:
    uris = meta.get("redirect_uris")
    if not isinstance(uris, list) or not 1 <= len(uris) <= MAX_REDIRECT_URIS:
        raise OAuthError("invalid_redirect_uri", f"Give 1 to {MAX_REDIRECT_URIS} redirect_uris.")
    if not all(_valid_redirect_uri(u) for u in uris):
        raise OAuthError(
            "invalid_redirect_uri",
            "redirect_uris must be https, or http on localhost, with no fragment.",
        )
    method = meta.get("token_endpoint_auth_method") or "client_secret_basic"
    if method not in AUTH_METHODS:
        raise OAuthError("invalid_client_metadata", "Unsupported token_endpoint_auth_method.")
    grant_types = meta.get("grant_types") or ["authorization_code"]
    if not isinstance(grant_types, list) or not set(grant_types) <= set(GRANT_TYPES):
        raise OAuthError("invalid_client_metadata", "Only authorization_code and refresh_token.")
    response_types = meta.get("response_types") or ["code"]
    if response_types != ["code"]:
        raise OAuthError("invalid_client_metadata", "Only the code response type.")
    client_uri = meta.get("client_uri")
    if client_uri is not None and not (
        isinstance(client_uri, str)
        and len(client_uri) <= MAX_URI_CHARS
        and urlsplit(client_uri).scheme == "https"
    ):
        client_uri = None

    secret = None if method == "none" else SECRET_PREFIX + secrets.token_urlsafe(32)
    client = OAuthClient(
        client_id=CLIENT_PREFIX + secrets.token_urlsafe(24),
        client_name=_clean_name(meta.get("client_name")),
        client_uri=client_uri,
        redirect_uris=list(dict.fromkeys(uris)),
        token_endpoint_auth_method=method,
        client_secret_hash=_hash(secret) if secret else None,
    )
    db.add(client)
    db.flush()
    return client, secret


def registration_response(client: OAuthClient, secret: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "client_id": client.client_id,
        "client_id_issued_at": int((client.created_at or _now()).timestamp()),
        "client_name": client.client_name,
        "redirect_uris": client.redirect_uris,
        "token_endpoint_auth_method": client.token_endpoint_auth_method,
        "grant_types": list(GRANT_TYPES),
        "response_types": ["code"],
    }
    if client.client_uri:
        out["client_uri"] = client.client_uri
    if secret:
        out["client_secret"] = secret
        out["client_secret_expires_at"] = 0
    return out


def get_client(db: Session, client_id: str | None) -> OAuthClient | None:
    if not client_id or not client_id.startswith(CLIENT_PREFIX) or len(client_id) > 64:
        return None
    return db.execute(
        select(OAuthClient).where(OAuthClient.client_id == client_id)
    ).scalar_one_or_none()


def authenticate_client(
    db: Session,
    *,
    client_id: str | None,
    client_secret: str | None,
    basic: tuple[str, str] | None,
) -> OAuthClient:
    """The token and revocation endpoints' client check."""
    if basic is not None:
        client_id, client_secret = basic
    client = get_client(db, client_id)
    if client is None:
        raise OAuthError("invalid_client", "Unknown client.", status=401)
    if client.token_endpoint_auth_method == "none":
        return client
    if not client_secret or not hmac.compare_digest(
        _hash(client_secret), client.client_secret_hash or ""
    ):
        raise OAuthError("invalid_client", "Client authentication failed.", status=401)
    return client


# ── Authorization request ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class AuthorizeRequest:
    client: OAuthClient
    redirect_uri: str
    scopes: str
    code_challenge: str
    state: str | None
    resource: str | None

    @property
    def redirect_host(self) -> str:
        return urlsplit(self.redirect_uri).hostname or ""

    @property
    def verified_name(self) -> str | None:
        return VERIFIED_HOSTS.get(self.redirect_host)


def validate_authorize(db: Session, params: dict[str, str], iss: str) -> AuthorizeRequest:
    """Check an authorization request. Raises OAuthError (show to the user)
    for a bad client or redirect URI, RedirectableError for the rest."""
    client = get_client(db, params.get("client_id"))
    if client is None:
        raise OAuthError("invalid_client", "This app is not registered with Clarumen.")
    redirect_uri = params.get("redirect_uri") or ""
    if not redirect_uri and len(client.redirect_uris) == 1:
        redirect_uri = client.redirect_uris[0]
    if redirect_uri not in client.redirect_uris:
        raise OAuthError("invalid_request", "The redirect address does not match this app.")
    if not _valid_redirect_uri(redirect_uri):
        # Registered before the stricter check: never redirect there.
        raise OAuthError("invalid_request", "This app's redirect address is not allowed.")

    partial = AuthorizeRequest(client, redirect_uri, "", "", params.get("state") or None, None)
    if params.get("response_type") != "code":
        raise RedirectableError(partial, "unsupported_response_type", "Use response_type=code.")
    challenge = params.get("code_challenge") or ""
    if params.get("code_challenge_method") != "S256" or not _PKCE_CHARS.match(challenge):
        raise RedirectableError(
            partial, "invalid_request", "PKCE with code_challenge_method=S256 is required."
        )
    try:
        scopes = mcp_auth.normalise_scopes((params.get("scope") or "").split() or None)
    except ValueError:
        raise RedirectableError(partial, "invalid_scope", "Unknown scope.") from None
    resource = params.get("resource") or None
    if resource is not None and resource.rstrip("/.") != resource_url(iss):
        raise RedirectableError(partial, "invalid_target", "Unknown resource.")
    return AuthorizeRequest(client, redirect_uri, scopes, challenge, partial.state, resource)


def _redirect(req: AuthorizeRequest, iss: str, **params: str) -> str:
    query = {k: v for k, v in params.items() if v}
    if req.state:
        query["state"] = req.state
    query["iss"] = iss
    sep = "&" if urlsplit(req.redirect_uri).query else "?"
    return f"{req.redirect_uri}{sep}{urlencode(query)}"


def error_redirect(err: RedirectableError, iss: str) -> str:
    return _redirect(err.req, iss, error=err.error, error_description=err.description)


def deny(req: AuthorizeRequest, iss: str) -> str:
    return _redirect(req, iss, error="access_denied", error_description="The user said no.")


def approve(db: Session, account: Account, req: AuthorizeRequest, iss: str) -> str:
    if not mcp_auth.may_use_mcp(db, account):
        raise OAuthError(
            "access_denied", "Connecting apps is not switched on for this account.", status=403
        )
    raw = CODE_PREFIX + secrets.token_urlsafe(32)
    db.add(
        OAuthCode(
            code_hash=_hash(raw),
            client_pk=req.client.id,
            account_id=account.id,
            redirect_uri=req.redirect_uri,
            scopes=req.scopes,
            code_challenge=req.code_challenge,
            resource=req.resource,
            expires_at=_now() + CODE_TTL,
        )
    )
    db.flush()
    return _redirect(req, iss, code=raw)


# ── Tokens ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class AuditEvent:
    """An auth_events row for the API layer to write (it has the request)."""

    event_type: str
    account_id: UUID
    meta: dict[str, Any]


def _note(
    audit: list[AuditEvent] | None,
    event_type: str,
    account_id: UUID,
    client: OAuthClient,
    grant: OAuthGrant | None,
) -> None:
    if audit is None:
        return
    meta: dict[str, Any] = {"client_id": client.client_id, "app": client.client_name}
    if grant is not None and grant.id is not None:
        meta["grant_id"] = str(grant.id)
    audit.append(AuditEvent(event_type, account_id, meta))


def _issue_pair(db: Session, grant: OAuthGrant) -> dict[str, Any]:
    access = ACCESS_PREFIX + secrets.token_urlsafe(32)
    refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
    now = _now()
    db.add_all(
        [
            OAuthToken(
                grant_id=grant.id,
                kind="access",
                token_hash=_hash(access),
                expires_at=now + ACCESS_TTL,
            ),
            OAuthToken(
                grant_id=grant.id,
                kind="refresh",
                token_hash=_hash(refresh),
                expires_at=min(now + REFRESH_TTL, grant.created_at + GRANT_MAX_AGE),
            ),
        ]
    )
    db.flush()
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": int(ACCESS_TTL.total_seconds()),
        "refresh_token": refresh,
        "scope": grant.scopes,
    }


def revoke_grant(db: Session, grant: OAuthGrant) -> None:
    now = _now()
    if grant.revoked_at is None:
        grant.revoked_at = now
    db.execute(
        update(OAuthToken)
        .where(OAuthToken.grant_id == grant.id, OAuthToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.flush()


def _pkce_ok(verifier: str, challenge: str) -> bool:
    if not _PKCE_CHARS.match(verifier or ""):
        return False
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(expected, challenge)


def exchange_code(
    db: Session,
    client: OAuthClient,
    *,
    code: str,
    redirect_uri: str | None,
    code_verifier: str,
    resource: str | None,
    audit: list[AuditEvent] | None = None,
) -> dict[str, Any]:
    row = db.execute(
        select(OAuthCode).where(OAuthCode.code_hash == _hash(code or "")).with_for_update()
    ).scalar_one_or_none()
    bad = OAuthError("invalid_grant", "The code is invalid, expired or already used.")
    if row is None or row.client_pk != client.id:
        raise bad
    if row.used_at is not None:
        # A replayed code: kill what it produced (RFC 6749 4.1.2).
        grant = _live_grant(db, row.account_id, client.id)
        if grant is not None:
            revoke_grant(db, grant)
        _note(audit, "oauth_code_replay", row.account_id, client, grant)
        raise bad
    row.used_at = _now()
    if row.expires_at < _now():
        raise bad
    # The redirect URI must be repeated (RFC 6749 4.1.3), except by a client
    # with only one, which may also leave it out of the authorization request.
    if redirect_uri is None and len(client.redirect_uris) == 1:
        redirect_uri = row.redirect_uri
    if redirect_uri != row.redirect_uri:
        raise bad
    if not _pkce_ok(code_verifier, row.code_challenge):
        raise OAuthError("invalid_grant", "PKCE verification failed.")
    if resource and resource != row.resource and row.resource is not None:
        raise OAuthError("invalid_target", "The resource does not match the authorization.")

    account = db.get(Account, row.account_id)
    if account is None or not mcp_auth.may_use_mcp(db, account):
        raise bad
    grant = _live_grant(db, row.account_id, client.id)
    if grant is None:
        grant = OAuthGrant(
            account_id=row.account_id, client_pk=client.id, scopes=row.scopes, created_at=_now()
        )
        db.add(grant)
        db.flush()
    else:
        grant.scopes = row.scopes
        grant.created_at = _now()  # a fresh approval starts a new GRANT_MAX_AGE
    client.last_used_at = _now()
    _note(audit, "oauth_token_issued", row.account_id, client, grant)
    return _issue_pair(db, grant)


def _live_grant(db: Session, account_id: UUID, client_pk: UUID) -> OAuthGrant | None:
    return db.execute(
        select(OAuthGrant).where(
            OAuthGrant.account_id == account_id,
            OAuthGrant.client_pk == client_pk,
            OAuthGrant.revoked_at.is_(None),
        )
    ).scalar_one_or_none()


def refresh(
    db: Session,
    client: OAuthClient,
    *,
    refresh_token: str,
    scope: str | None,
    audit: list[AuditEvent] | None = None,
) -> dict[str, Any]:
    row = db.execute(
        select(OAuthToken)
        .where(OAuthToken.token_hash == _hash(refresh_token or ""), OAuthToken.kind == "refresh")
        .with_for_update()
    ).scalar_one_or_none()
    bad = OAuthError("invalid_grant", "The refresh token is invalid or expired.")
    if row is None:
        raise bad
    grant = db.get(OAuthGrant, row.grant_id)
    if grant is None or grant.client_pk != client.id:
        raise bad
    if row.rotated_at is not None:
        # Reuse of a spent refresh token: someone else may hold it.
        revoke_grant(db, grant)
        _note(audit, "oauth_refresh_reuse", grant.account_id, client, grant)
        raise bad
    if row.revoked_at is not None or grant.revoked_at is not None or row.expires_at < _now():
        raise bad
    if grant.created_at + GRANT_MAX_AGE < _now():
        raise bad
    if scope:
        asked = set(scope.split())
        if not asked or not asked <= grant.scope_set:
            raise OAuthError("invalid_scope", "A refresh cannot add scopes.")
        # Narrowing is kept for the whole connection: tokens carry no scope
        # of their own, so the grant is what every token is checked against.
        grant.scopes = " ".join(s for s in mcp_auth.SCOPES if s in asked)
    account = db.get(Account, grant.account_id)
    if account is None or not mcp_auth.may_use_mcp(db, account):
        raise bad
    row.rotated_at = _now()
    client.last_used_at = _now()
    _note(audit, "oauth_token_refreshed", grant.account_id, client, grant)
    return _issue_pair(db, grant)


def revoke_token(db: Session, client: OAuthClient, token: str) -> None:
    """RFC 7009: always succeeds from the client's point of view. Revoking a
    refresh token ends the whole grant; an access token only itself."""
    row = db.execute(
        select(OAuthToken).where(OAuthToken.token_hash == _hash(token or ""))
    ).scalar_one_or_none()
    if row is None:
        return
    grant = db.get(OAuthGrant, row.grant_id)
    if grant is None or grant.client_pk != client.id:
        return
    if row.kind == "refresh":
        revoke_grant(db, grant)
    elif row.revoked_at is None:
        row.revoked_at = _now()


@dataclass(frozen=True)
class Resolved:
    grant: OAuthGrant
    account: Account
    client: OAuthClient


def resolve_access_token(db: Session, raw: str) -> Resolved | None:
    """The grant behind a live access token, or None. Commits a debounced
    last_used_at bump, like mcp_auth.resolve_token."""
    if not raw or not raw.startswith(ACCESS_PREFIX):
        return None
    row = db.execute(
        select(OAuthToken).where(OAuthToken.token_hash == _hash(raw), OAuthToken.kind == "access")
    ).scalar_one_or_none()
    now = _now()
    if row is None or row.revoked_at is not None or row.expires_at < now:
        return None
    grant = db.get(OAuthGrant, row.grant_id)
    if grant is None or grant.revoked_at is not None:
        return None
    account = db.get(Account, grant.account_id)
    if account is None or not mcp_auth.may_use_mcp(db, account):
        return None
    client = db.get(OAuthClient, grant.client_pk)
    if client is None:
        return None
    if grant.last_used_at is None or now - grant.last_used_at >= LAST_USED_DEBOUNCE:
        grant.last_used_at = now
        db.commit()
    return Resolved(grant, account, client)


def live_grants(db: Session, account_id: UUID) -> list[tuple[OAuthGrant, OAuthClient]]:
    return list(
        db.execute(
            select(OAuthGrant, OAuthClient)
            .join(OAuthClient, OAuthClient.id == OAuthGrant.client_pk)
            .where(OAuthGrant.account_id == account_id, OAuthGrant.revoked_at.is_(None))
            .order_by(OAuthGrant.created_at.desc())
        ).all()
    )


def display_name(client: OAuthClient) -> tuple[str, bool]:
    """(name to show, verified). Verified only when every redirect URI is on a
    known host, so a look-alike client cannot borrow the name."""
    if not all(_valid_redirect_uri(u) for u in client.redirect_uris):
        return client.client_name, False
    hosts = {urlsplit(u).hostname or "" for u in client.redirect_uris}
    names = {VERIFIED_HOSTS.get(h) for h in hosts}
    if len(names) == 1 and None not in names:
        return next(iter(names)) or client.client_name, True
    return client.client_name, False
