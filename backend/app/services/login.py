"""Start a signed-in session for an account that has already proved who it is.

Used by password and Google sign-in (api/auth_local.py). Magic-link verify in
api/auth.py keeps its own copy of these steps because it also handles invite
redemption, the sign-up cap and login binding, none of which apply here:
these methods only sign in accounts that already exist.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Request, Response
from sqlalchemy.orm import Session

from app.config import settings
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.services import rate_limit
from app.services.seed import seed_account_defaults
from app.services.session import COOKIE_NAME, decode_session, encode_session

log = logging.getLogger(__name__)

SESSION_MAX_AGE = 60 * 60 * 24 * 30


def is_secure(request: Request) -> bool:
    fwd = request.headers.get("x-forwarded-proto", "").lower()
    if fwd:
        return fwd == "https"
    return request.url.scheme == "https"


def start_session(
    db: Session,
    *,
    account: Account,
    request: Request,
    response: Response,
    existing_cookie: str | None,
    method: str,
) -> bool:
    """Create the session row, set the cookie and commit.

    Returns True when this is the account's first sign-in. `method` is
    recorded on the audit rows ("password" or "google").
    """
    from app.api.auth import _emit_auth_event
    from app.services.analytics import track

    now = datetime.now(UTC)

    # Replace, and revoke, a session this browser already carried.
    if existing_cookie:
        old_sid = decode_session(existing_cookie)
        try:
            old = db.get(AuthSession, UUID(old_sid)) if old_sid else None
        except ValueError:
            old = None
        if old is not None and old.revoked_at is None:
            old.revoked_at = now
            _emit_auth_event(
                db,
                account_id=old.account_id,
                event_type="session_replaced",
                request=request,
                meta={"session_id": str(old.id)},
            )

    ua = (request.headers.get("user-agent") or "")[:512] or None
    auth_session = AuthSession(account_id=account.id, ua=ua, ip=rate_limit.client_ip(request))
    db.add(auth_session)
    db.flush()

    is_new_account = account.first_verified_at is None
    if is_new_account:
        account.first_verified_at = now
    _emit_auth_event(
        db,
        account_id=account.id,
        event_type="verify_success",
        request=request,
        meta={
            "method": method,
            "is_new_account": is_new_account,
            "session_id": str(auth_session.id),
        },
    )
    _emit_auth_event(
        db,
        account_id=account.id,
        event_type="session_created",
        request=request,
        meta={"session_id": str(auth_session.id), "method": method},
    )
    db.commit()
    # After the commit: track() writes on its own connection, and an event row
    # referencing this account would wait on our uncommitted update to it
    # (a google_sub link touches a unique column, which locks the row's key).
    track("signup_completed" if is_new_account else "login_completed", account_id=account.id)

    response.set_cookie(
        key=COOKIE_NAME,
        value=encode_session(str(auth_session.id)),
        httponly=True,
        secure=is_secure(request),
        samesite="lax",
        max_age=SESSION_MAX_AGE,
        domain=settings.cookie_domain,
    )

    try:
        seed_account_defaults(db, account.id)
    except Exception:
        log.exception("Failed to seed defaults for account %s; sign-in proceeds", account.id)

    return is_new_account
