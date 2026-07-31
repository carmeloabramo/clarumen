"""Shared FastAPI dependencies."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.services.session import COOKIE_NAME, decode_session

# Idle timeout: a session unused for this duration is treated as expired.
# 14 days is shorter than the 30-day cookie max-age — the cookie may still
# round-trip but the server-side row enforces a tighter window.
_IDLE_TIMEOUT = timedelta(days=14)

# Debounce last_seen_at writes: an authenticated request within this
# window of the last touch does not re-write the column. Reduces write
# contention on the auth_sessions row from every authenticated request
# down to roughly one write per minute per session.
_LAST_SEEN_DEBOUNCE = timedelta(seconds=60)


def _resolve_session(token: str, db: Session) -> AuthSession | None:
    """Decode the cookie, look up the auth_sessions row, validate it.

    Returns None when the cookie is invalid, the row is missing, the row
    is revoked, or the session has been idle past ``_IDLE_TIMEOUT``.
    Callers raise 401 on None.

    Side effects:
      - Bumps ``last_seen_at = now()`` on every resolve that crosses the
        ``_LAST_SEEN_DEBOUNCE`` window. Debounced to once per minute per
        session so the auth_sessions row doesn't churn on every read
        endpoint.
      - Marks an idle-timed-out row ``revoked_at = now()`` before
        rejecting it. Without this the row just sat there forever with
        ``revoked_at IS NULL`` — functionally unusable (this function
        already 401s it) but still showing up as "active" in
        `GET /auth/sessions` (Settings → Active sessions), which only
        filters on ``revoked_at IS NULL``. A session idle past 14 days
        only gets swept here if someone tries to use its cookie again;
        `api/auth.py::list_sessions` does a proactive bulk sweep on every
        listing so genuinely abandoned sessions (nobody ever retries
        them) don't linger in the UI either.
    """
    sid_raw = decode_session(token)
    if not sid_raw:
        return None
    try:
        sid = UUID(sid_raw)
    except ValueError:
        return None
    row = db.get(AuthSession, sid)
    if row is None:
        return None
    if row.revoked_at is not None:
        return None

    now = datetime.now(UTC)
    if (now - row.last_seen_at) > _IDLE_TIMEOUT:
        row.revoked_at = now
        db.commit()
        return None

    # Debounced last_seen_at touch. Committed on its own — NOT left to the
    # end of the request. get_db() never commits (it only yields + closes),
    # so a bare flush() here was rolled back on session close for every
    # read-only endpoint. That silently froze the idle window at the
    # session's last *write*, turning the documented sliding 14-day idle
    # timeout into "14 days since your last write action". Committing the
    # bump in isolation is correct: "this session was seen at <now>" is true
    # regardless of whether the rest of the request later fails. Debounced to
    # once per minute per session, so this is ~1 commit/min/session, not
    # per-request churn.
    if (now - row.last_seen_at) > _LAST_SEEN_DEBOUNCE:
        row.last_seen_at = now
        db.commit()

    return row


def current_account_id(
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> UUID:
    """Resolve the ja_session cookie to an account_id.

    Post-Bucket-B (PR 7): cookie carries a signed ``session_id`` (uuid)
    rather than ``account_id`` directly. Lookup goes
    cookie → session_id → auth_sessions row → account_id, with
    revocation + idle-timeout checks at the session layer.
    """
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    row = _resolve_session(session, db)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return row.account_id


def current_session(
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> AuthSession:
    """Resolve the ja_session cookie to the full ``AuthSession`` row.

    Use when an endpoint needs to know WHICH session this request is
    riding (e.g. ``POST /auth/sessions/revoke-all`` excludes the current
    session from the bulk-revoke). Same auth invariants as
    ``current_account_id``.
    """
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    row = _resolve_session(session, db)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return row


def require_admin(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> UUID:
    a = db.get(Account, aid)
    if not a or not a.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    return aid


def require_admin_account(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Account:
    """Like ``require_admin`` but returns the loaded ``Account``.

    Use when the endpoint needs other Account fields — avoids a second
    ``db.get(Account, aid)`` round-trip.
    """
    a = db.get(Account, aid)
    if not a or not a.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    return a


# Step-up window for destructive / prompt-editing admin routes. Mirrors
# auth.py's _EMAIL_CHANGE_REAUTH_WINDOW: the session must have been
# CREATED (signed in) within this window — last_seen_at doesn't count,
# or a stolen long-lived cookie would keep itself fresh by being used.
_ADMIN_STEPUP_WINDOW = timedelta(hours=1)


def require_recent_admin(
    session_row: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> Account:
    """``require_admin_account`` + step-up re-auth (improvement report P1-1).

    Admin privilege otherwise rides the ordinary 30-day session cookie; one
    stolen admin cookie would allow account deletion and editing the prompt
    templates every tenant's LLM calls execute. Routes that can destroy
    data or poison prompts demand a session younger than
    ``_ADMIN_STEPUP_WINDOW`` — the attacker would need a fresh magic-link
    login, not just the cookie. 403 ``reauth_required`` matches the
    email-change step-up contract.
    """
    a = db.get(Account, session_row.account_id)
    if not a or not a.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    if datetime.now(UTC) - session_row.created_at > _ADMIN_STEPUP_WINDOW:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="reauth_required")
    return a


def current_account(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Account:
    """Like ``current_account_id`` but returns the loaded ``Account``.

    Use when the endpoint needs Account fields beyond the id (e.g. the
    candidate's ``name`` for a download filename) — avoids a redundant
    ``db.get(Account, aid)`` round-trip when the row is already authenticated.
    Mirrors the ``require_admin`` / ``require_admin_account`` pair.
    """
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found")
    return a


def require_active_subscription(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> UUID:
    a = db.get(Account, aid)
    if not a or a.subscription_status != "active":
        raise HTTPException(status_code=402, detail="Active subscription required")
    return aid


def require_plan(*tiers: str):
    """Dependency factory enforcing membership in one of ``*tiers``.

    Phase 2.0 foundation. Not wired into any endpoint yet — Phase 2.2 enforcement
    will apply this to the 4 LLM-triggering endpoints (job add, tailoring, coach
    turn, CV upload). The existing ``require_active_subscription`` keeps working
    unchanged until Stripe (Phase 2.1) takes over.

    Values come from ``accounts.plan_tier`` — see docs/14-pricing.md.
    """
    allowed = set(tiers)

    def _dep(account: Account = Depends(current_account)) -> Account:
        if account.plan_tier not in allowed:
            # Fixed user-facing copy. Internal tier names stay out of the
            # client response; the API client maps the 402 to its own CTA copy.
            raise HTTPException(status_code=402, detail="Upgrade required")
        return account

    return _dep
