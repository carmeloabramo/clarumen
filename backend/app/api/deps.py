"""Shared FastAPI dependencies."""

from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.session import COOKIE_NAME, PROFILE_COOKIE_NAME, decode_account, decode_profile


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


def current_profile_id(
    profile_session: str | None = Cookie(default=None, alias=PROFILE_COOKIE_NAME),
    account_id: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> UUID:
    if not profile_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No active profile")
    pid_str = decode_profile(profile_session)
    if not pid_str:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid profile session")
    try:
        pid = UUID(pid_str)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid profile id") from e

    from app.models.profile import Profile
    p = db.get(Profile, pid)
    if not p or p.account_id != account_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Profile does not belong to account")
    return pid


def require_self(
    profile_id: UUID,
    current: UUID = Depends(current_profile_id),
) -> UUID:
    if profile_id != current:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return profile_id


def require_admin(
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> UUID:
    from app.models.profile import Profile
    p = db.get(Profile, pid)
    if not p or not p.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    return pid


def require_admin_profile(
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
):
    """Like ``require_admin`` but returns the loaded ``Profile``.

    Use when the endpoint needs ``account_id`` or other Profile fields —
    avoids a second ``db.get(Profile, pid)`` round-trip.
    """
    from app.models.profile import Profile
    p = db.get(Profile, pid)
    if not p or not p.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    return p


def require_active_subscription(
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> UUID:
    from app.models.profile import Profile
    p = db.get(Profile, pid)
    if not p or p.subscription_status != "active":
        raise HTTPException(status_code=402, detail="Active subscription required")
    return pid
