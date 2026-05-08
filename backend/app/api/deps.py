"""Shared FastAPI dependencies."""

from uuid import UUID

from fastapi import Cookie, HTTPException, status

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
