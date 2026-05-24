"""Shared FastAPI dependencies."""

from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.account import Account
from app.services.session import COOKIE_NAME, decode_account


def current_account_id(session: str | None = Cookie(default=None, alias=COOKIE_NAME)) -> UUID:
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    aid = decode_account(session)
    if not aid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    try:
        return UUID(aid)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid account id") from e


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
