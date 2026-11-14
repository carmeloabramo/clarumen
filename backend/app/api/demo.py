"""Demo mode endpoints. Rules and fences: services/demo.py.

Two routers:
  * ``admin_router`` (``/admin/demo``) — the owner resets the sample cast and
    opens one of them. Reset and enter require a recent admin session
    (step-up), like every other admin write that changes who is signed in or
    what exists.
  * ``router`` (``/auth/demo``) — inside a demo session: list the cast,
    switch person, exit back to the admin session.
"""
from __future__ import annotations

import ipaddress
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event, _is_secure
from app.api.deps import current_session, require_admin, require_recent_admin
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.services import demo, rate_limit
from app.services.session import COOKIE_NAME, encode_session

admin_router = APIRouter(prefix="/admin/demo", tags=["demo"])
router = APIRouter(prefix="/auth/demo", tags=["demo"])


class DemoPerson(BaseModel):
    account_id: UUID
    key: str
    label: str
    current: bool = False


class DemoStateOut(BaseModel):
    people: list[DemoPerson]


def _set_cookie(response: Response, request: Request, session: AuthSession) -> None:
    # Same cookie, same attributes as /auth/verify — see api/auth.py.
    response.set_cookie(
        key=COOKIE_NAME,
        value=encode_session(str(session.id)),
        httponly=True,
        secure=_is_secure(request),
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
        domain=settings.cookie_domain,
    )


def _clear_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=COOKIE_NAME,
        httponly=True,
        secure=_is_secure(request),
        samesite="lax",
        domain=settings.cookie_domain,
    )


def _client_meta(request: Request) -> dict:
    ip = rate_limit.client_ip(request)
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        # `auth_sessions.ip` is INET; anything that is not an address (a test
        # client's "testclient", a malformed proxy header) is stored as NULL
        # rather than failing the sign-in.
        ip = None
    return {"ua": (request.headers.get("user-agent") or "")[:512] or None, "ip": ip}


def _http(e: demo.DemoError) -> HTTPException:
    status = 404 if e.code == "not_a_demo_account" else 409
    return HTTPException(status_code=status, detail={"code": e.code, "message": e.message})


# ── admin ────────────────────────────────────────────────────────────────────


@admin_router.get("", response_model=DemoStateOut)
def demo_state(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DemoStateOut:
    return DemoStateOut(people=[DemoPerson(**p) for p in demo.people(db)])


@admin_router.post("/reset", response_model=DemoStateOut)
def reset(
    request: Request,
    admin: Account = Depends(require_recent_admin),
    db: Session = Depends(get_db),
) -> DemoStateOut:
    result = demo.reset_demo(db)
    _emit_auth_event(
        db, account_id=admin.id, event_type="demo_reset", request=request, meta=result,
    )
    db.commit()
    return DemoStateOut(people=[DemoPerson(**p) for p in demo.people(db)])


@admin_router.post("/enter/{account_id}")
def enter(
    account_id: UUID,
    request: Request,
    response: Response,
    admin: Account = Depends(require_recent_admin),
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> dict:
    try:
        session = demo.enter(db, current, account_id, **_client_meta(request))
    except demo.DemoError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=admin.id, event_type="demo_entered", request=request,
        meta={"demo_account": str(account_id), "demo_session": str(session.id)},
    )
    db.commit()
    _set_cookie(response, request, session)
    return {"ok": True}


# ── inside a demo session ────────────────────────────────────────────────────


@router.get("/people", response_model=DemoStateOut)
def people(
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> DemoStateOut:
    if not demo.in_demo_session(db, current):
        raise HTTPException(status_code=404, detail="Not found")
    return DemoStateOut(people=[
        DemoPerson(**p, current=p["account_id"] == current.account_id)
        for p in demo.people(db)
    ])


@router.post("/switch/{account_id}")
def switch(
    account_id: UUID,
    request: Request,
    response: Response,
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> dict:
    try:
        session = demo.switch(db, current, account_id, **_client_meta(request))
    except demo.DemoError as e:
        raise _http(e) from e
    db.commit()
    _set_cookie(response, request, session)
    return {"ok": True}


@router.post("/exit")
def exit_demo(
    request: Request,
    response: Response,
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> dict:
    """Back to the admin session that opened the demo, or signed out if that
    session has since ended."""
    try:
        parent = demo.exit_demo(db, current)
    except demo.DemoError as e:
        raise _http(e) from e
    db.commit()
    if parent is None:
        _clear_cookie(response, request)
        return {"ok": True, "restored": False}
    _set_cookie(response, request, parent)
    return {"ok": True, "restored": True}
