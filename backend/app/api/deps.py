"""Shared FastAPI dependencies."""

from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.session import COOKIE_NAME, decode


def current_profile_id(session: str | None = Cookie(default=None, alias=COOKIE_NAME)) -> UUID:
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No active profile")
    pid = decode(session)
    if not pid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    try:
        return UUID(pid)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid profile id"
        ) from e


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


def require_active_subscription(
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> UUID:
    from app.models.profile import Profile
    p = db.get(Profile, pid)
    if not p or p.subscription_status != "active":
        raise HTTPException(status_code=402, detail="Active subscription required")
    return pid
