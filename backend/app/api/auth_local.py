"""Password and Google sign-in, for self-hosted installs (2026-12-16).

Both are off by default (settings.password_login_enabled, google_client_*),
so the hosted magic-link setup is unchanged. Neither method creates an
account: they sign in an account that already exists, made by
`python -m app.cli create-admin` or by an admin. That keeps the sign-up
cap, invites and onboarding consent on their one path (magic-link verify).

Google sign-in is the OpenID Connect code flow with PKCE. The ID token comes
straight from Google's token endpoint over TLS, authenticated with the client
secret, so its signature check is optional (OIDC Core 3.1.3.7, item 6); the
issuer, audience, expiry, nonce and verified-email claims are still checked.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event
from app.api.deps import current_session
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.services import passwords, rate_limit
from app.services.login import is_secure, start_session
from app.services.session import COOKIE_NAME

log = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
GOOGLE_STATE_COOKIE = "ja_google_oauth"
_GOOGLE_STATE_TTL = 600
_GOOGLE_COOKIE_PATH = "/api/auth/google"

# Setting a password without knowing a current one needs a recent sign-in,
# the same step-up window as changing the login email.
_SET_PASSWORD_REAUTH_WINDOW = timedelta(hours=1)

_INVALID = "Wrong email or password."


def google_enabled() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def google_redirect_uri() -> str:
    """Where Google sends the browser back. It must be the address the app is
    opened on, so the session cookie lands on that host."""
    return f"{settings.base_url.rstrip('/')}/api/auth/google/callback"


class MethodsOut(BaseModel):
    magic_link: bool
    password: bool
    google: bool


@router.get("/methods", response_model=MethodsOut)
def sign_in_methods() -> MethodsOut:
    return MethodsOut(
        magic_link=settings.magic_link_enabled,
        password=settings.password_login_enabled,
        google=google_enabled(),
    )


# ── Password ────────────────────────────────────────────────────────────────


class PasswordLoginBody(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


def _find_by_email(db: Session, email: str) -> Account | None:
    return (
        db.query(Account)
        .filter(func.lower(Account.email) == email.strip().lower())
        .one_or_none()
    )


@router.post("/password/login")
def password_login(
    body: PasswordLoginBody,
    request: Request,
    response: Response,
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> dict:
    if not settings.password_login_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    email = str(body.email).strip().lower()
    too_many = "Too many sign-in attempts. Wait a few minutes and try again."
    rate_limit.check_keyed("pw_login_ip", rate_limit.client_ip(request), 20, 900, detail=too_many)
    rate_limit.check_keyed("pw_login_email", email, 10, 900, detail=too_many)

    account = _find_by_email(db, email)
    ok = passwords.verify_password(body.password, account.password_hash if account else None)
    if not ok or account is None or account.is_demo:
        _emit_auth_event(
            db,
            account_id=account.id if account else None,
            event_type="verify_failure",
            request=request,
            meta={"method": "password", "reason": "bad_credentials"},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=_INVALID)

    is_new = start_session(
        db,
        account=account,
        request=request,
        response=response,
        existing_cookie=session,
        method="password",
    )
    return {"ok": True, "account_id": str(account.id), "is_new_account": is_new}


class PasswordStatusOut(BaseModel):
    enabled: bool
    has_password: bool


@router.get("/password", response_model=PasswordStatusOut)
def password_status(
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> PasswordStatusOut:
    account = db.get(Account, current.account_id)
    return PasswordStatusOut(
        enabled=settings.password_login_enabled,
        has_password=bool(account and account.password_hash),
    )


class SetPasswordBody(BaseModel):
    new_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    current_password: str | None = Field(default=None, max_length=passwords.MAX_LENGTH)


@router.post("/password", status_code=200)
def set_password(
    body: SetPasswordBody,
    request: Request,
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> dict:
    """Set or change the signed-in account's password.

    With a password already set, the current one is required. Without one,
    the session must be recent (signed in within the last hour)."""
    if not settings.password_login_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    account = db.get(Account, current.account_id)
    if account is None or account.is_demo:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed")

    rate_limit.check_keyed("pw_set", str(account.id), 10, 900)

    if account.password_hash:
        if not body.current_password or not passwords.verify_password(
            body.current_password, account.password_hash
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="wrong_current_password"
            )
    else:
        created = current.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        if datetime.now(UTC) - created > _SET_PASSWORD_REAUTH_WINDOW:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="reauth_required")

    problem = passwords.validate(body.new_password)
    if problem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=problem)

    account.password_hash = passwords.hash_password(body.new_password)
    _emit_auth_event(db, account_id=account.id, event_type="password_set", request=request)
    db.commit()
    return {"ok": True}


# ── Google ──────────────────────────────────────────────────────────────────


def _state_signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt="google-oauth-v1")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _login_error(code: str) -> RedirectResponse:
    base = settings.base_url.rstrip("/")
    resp = RedirectResponse(f"{base}/login?sso_error={code}", status_code=302)
    resp.delete_cookie(GOOGLE_STATE_COOKIE, path=_GOOGLE_COOKIE_PATH)
    return resp


@router.get("/google/start")
def google_start(request: Request) -> RedirectResponse:
    if not google_enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    state = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": google_redirect_uri(),
        "response_type": "code",
        "scope": "openid email",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    resp = RedirectResponse(f"{GOOGLE_AUTHORIZE_URL}?{urlencode(params)}", status_code=302)
    resp.set_cookie(
        GOOGLE_STATE_COOKIE,
        _state_signer().dumps({"s": state, "n": nonce, "v": verifier}),
        max_age=_GOOGLE_STATE_TTL,
        httponly=True,
        secure=is_secure(request),
        samesite="lax",
        path=_GOOGLE_COOKIE_PATH,
    )
    return resp


def _id_token_claims(id_token: str) -> dict:
    """The payload of a JWT, without a signature check (see module docstring)."""
    parts = id_token.split(".")
    if len(parts) != 3:
        raise ValueError("not a JWT")
    padded = parts[1] + "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(padded))


def check_google_claims(claims: dict, *, nonce: str, now: float | None = None) -> tuple[str, str]:
    """Return (sub, email) when the claims are acceptable, else raise ValueError."""
    now = time.time() if now is None else now
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise ValueError("issuer")
    aud = claims.get("aud")
    if aud != settings.google_client_id and not (
        isinstance(aud, list) and settings.google_client_id in aud
    ):
        raise ValueError("audience")
    if float(claims.get("exp", 0)) < now:
        raise ValueError("expired")
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise ValueError("nonce")
    if claims.get("email_verified") not in (True, "true"):
        raise ValueError("email_unverified")
    sub, email = claims.get("sub"), claims.get("email")
    if not sub or not email:
        raise ValueError("claims")
    return str(sub), str(email).strip().lower()


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    state_cookie: str | None = Cookie(default=None, alias=GOOGLE_STATE_COOKIE),
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    if not google_enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if error or not code or not state or not state_cookie:
        return _login_error("cancelled")
    try:
        saved = _state_signer().loads(state_cookie, max_age=_GOOGLE_STATE_TTL)
    except (BadSignature, SignatureExpired):
        return _login_error("expired")
    if not secrets.compare_digest(str(saved.get("s", "")), state):
        return _login_error("expired")

    rate_limit.check_keyed("google_cb_ip", rate_limit.client_ip(request), 30, 900)

    try:
        token_resp = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": google_redirect_uri(),
                "grant_type": "authorization_code",
                "code_verifier": saved["v"],
            },
            timeout=10,
        )
        token_resp.raise_for_status()
        sub, email = check_google_claims(
            _id_token_claims(token_resp.json()["id_token"]), nonce=saved["n"]
        )
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("google sign-in failed: %s", exc.__class__.__name__)
        return _login_error("failed")

    account = db.query(Account).filter(Account.google_sub == sub).one_or_none()
    if account is None:
        account = _find_by_email(db, email)
        if account is not None and account.google_sub is None and not account.is_demo:
            account.google_sub = sub
        else:
            account = None
    if account is None or account.is_demo:
        _emit_auth_event(
            db,
            account_id=None,
            event_type="verify_failure",
            request=request,
            meta={"method": "google", "reason": "no_account"},
        )
        db.commit()
        return _login_error("no_account")

    resp = RedirectResponse(f"{settings.base_url.rstrip('/')}/auth/done", status_code=302)
    is_new = start_session(
        db,
        account=account,
        request=request,
        response=resp,
        existing_cookie=session,
        method="google",
    )
    if is_new:
        resp.headers["location"] = f"{settings.base_url.rstrip('/')}/auth/done?new=1"
    resp.delete_cookie(GOOGLE_STATE_COOKIE, path=_GOOGLE_COOKIE_PATH)
    return resp
