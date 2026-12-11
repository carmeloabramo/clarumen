"""OAuth 2.1 endpoints for the MCP server (Phase 1b, PR 8).

Two routers:

- ``public_router`` (no prefix, mounted at the API root): the well-known
  metadata documents, ``/oauth/register``, ``/oauth/authorize``,
  ``/oauth/token`` and ``/oauth/revoke``. Called by MCP clients' servers, so
  no session cookie is read and errors use RFC 6749's JSON shape.
- ``router`` (under ``/api``): what the app's consent screen calls with the
  signed-in user's session: a preview of the request, then the decision.

``/oauth/authorize`` checks the request, then forwards the browser to the
app's consent page (``{BASE_URL}/oauth/authorize?...``) with the same query.
Everything is in ``services/oauth.py``.
"""

from __future__ import annotations

import base64
import binascii
from typing import Any
from urllib.parse import unquote, urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event
from app.api.deps import current_account
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.models.oauth import OAuthGrant
from app.models.platform import PlatformConfig
from app.services import mcp_auth, rate_limit
from app.services import oauth as svc

public_router = APIRouter(tags=["oauth"])
router = APIRouter(prefix="/oauth", tags=["oauth"])

REGISTRATIONS_PER_HOUR_PER_IP = 20
# The per-IP cap trusts X-Forwarded-For, which a caller can set, so a
# global cap bounds how many client rows a script can create in an hour.
REGISTRATIONS_PER_HOUR_GLOBAL = 200
TOKEN_CALLS_PER_MINUTE_PER_CLIENT = 30
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def _iss(request: Request) -> str:
    return svc.issuer(str(request.base_url))


def _error(err: svc.OAuthError) -> JSONResponse:
    headers = dict(_NO_STORE)
    if err.status == 401:
        headers["WWW-Authenticate"] = 'Basic realm="clarumen"'
    return JSONResponse(err.body(), status_code=err.status, headers=headers)


# ── Metadata ──────────────────────────────────────────────────────────────────


@public_router.get("/.well-known/oauth-protected-resource")
@public_router.get("/.well-known/oauth-protected-resource/mcp")
@public_router.get("/.well-known/oauth-protected-resource/mcp.")
def protected_resource(request: Request) -> JSONResponse:
    return JSONResponse(svc.protected_resource_metadata(_iss(request)))


@public_router.get("/.well-known/oauth-authorization-server")
def authorization_server(request: Request) -> JSONResponse:
    return JSONResponse(svc.server_metadata(_iss(request)))


# ── Registration ──────────────────────────────────────────────────────────────


@public_router.post("/oauth/register", status_code=201)
async def register(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    rate_limit.check_keyed(
        "oauth_register", rate_limit.client_ip(request), REGISTRATIONS_PER_HOUR_PER_IP, 3600
    )
    rate_limit.check_keyed("oauth_register_all", "all", REGISTRATIONS_PER_HOUR_GLOBAL, 3600)
    try:
        meta = await request.json()
    except ValueError:
        meta = None
    if not isinstance(meta, dict):
        return _error(svc.OAuthError("invalid_client_metadata", "Send a JSON object."))
    try:
        client, secret = svc.register_client(db, meta)
    except svc.OAuthError as e:
        return _error(e)
    db.commit()
    db.refresh(client)
    return JSONResponse(
        svc.registration_response(client, secret), status_code=201, headers=_NO_STORE
    )


# ── Authorization ─────────────────────────────────────────────────────────────


@public_router.get("/oauth/authorize")
def authorize(request: Request, db: Session = Depends(get_db)) -> Response:
    params = dict(request.query_params)
    iss = _iss(request)
    try:
        svc.validate_authorize(db, params, iss)
    except svc.RedirectableError as e:
        return RedirectResponse(svc.error_redirect(e, iss), status_code=302)
    except svc.OAuthError as e:
        return JSONResponse(e.body(), status_code=400)
    target = f"{settings.base_url.rstrip('/')}/oauth/authorize?{urlencode(params)}"
    return RedirectResponse(target, status_code=302)


class ConsentPreview(BaseModel):
    #: The name to show, and whether it comes from a known redirect host.
    app_name: str
    verified: bool
    #: Where the browser goes after the decision.
    redirect_host: str
    scopes: list[str]
    #: False when this account may not connect apps right now.
    available: bool
    email: str
    #: Jobs an outside app may add a day (platform_config.mcp_daily_job_cap).
    daily_job_cap: int


class Decision(BaseModel):
    params: dict[str, str]
    approve: bool


class DecisionOut(BaseModel):
    redirect_to: str


def _daily_cap(db: Session) -> int:
    row = db.get(PlatformConfig, 1)
    return int(row.mcp_daily_job_cap) if row is not None else 15


def _validated(db: Session, params: dict[str, str], iss: str) -> svc.AuthorizeRequest:
    try:
        return svc.validate_authorize(db, params, iss)
    except svc.OAuthError as e:
        raise HTTPException(status_code=400, detail=e.description) from None


@router.post("/authorize/preview", response_model=ConsentPreview)
def consent_preview(
    body: Decision,
    request: Request,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> ConsentPreview:
    req = _validated(db, body.params, _iss(request))
    verified = req.verified_name
    return ConsentPreview(
        app_name=verified or req.client.client_name,
        verified=verified is not None,
        redirect_host=req.redirect_host,
        scopes=req.scopes.split(),
        available=mcp_auth.may_use_mcp(db, account),
        email=account.email,
        daily_job_cap=_daily_cap(db),
    )


@router.post("/authorize", response_model=DecisionOut)
def consent_decision(
    body: Decision,
    request: Request,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> DecisionOut:
    iss = _iss(request)
    req = _validated(db, body.params, iss)
    if not body.approve:
        return DecisionOut(redirect_to=svc.deny(req, iss))
    try:
        url = svc.approve(db, account, req, iss)
    except svc.OAuthError as e:
        raise HTTPException(status_code=e.status, detail=e.description) from None
    _emit_auth_event(
        db,
        account_id=account.id,
        event_type="oauth_app_approved",
        request=request,
        meta={
            "client_id": req.client.client_id,
            "app": req.client.client_name,
            "redirect_host": req.redirect_host,
            "scopes": req.scopes,
        },
    )
    db.commit()
    return DecisionOut(redirect_to=url)


# ── Token and revocation ──────────────────────────────────────────────────────


def _basic(request: Request) -> tuple[str, str] | None:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic" or not value:
        return None
    try:
        decoded = base64.b64decode(value.strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None
    cid, sep, secret = decoded.partition(":")
    return (unquote(cid), unquote(secret)) if sep else None


async def _form(request: Request) -> dict[str, str]:
    form = await request.form()
    return {k: v for k, v in form.items() if isinstance(v, str)}


def _client(db: Session, request: Request, form: dict[str, str]):
    client = svc.authenticate_client(
        db,
        client_id=form.get("client_id"),
        client_secret=form.get("client_secret"),
        basic=_basic(request),
    )
    rate_limit.check_keyed("oauth_token", client.client_id, TOKEN_CALLS_PER_MINUTE_PER_CLIENT, 60)
    return client


@public_router.post("/oauth/token")
async def token(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    form = await _form(request)
    audit: list[svc.AuditEvent] = []
    try:
        client = _client(db, request, form)
        grant_type = form.get("grant_type")
        if grant_type == "authorization_code":
            out: dict[str, Any] = svc.exchange_code(
                db,
                client,
                code=form.get("code", ""),
                redirect_uri=form.get("redirect_uri"),
                code_verifier=form.get("code_verifier", ""),
                resource=form.get("resource"),
                audit=audit,
            )
        elif grant_type == "refresh_token":
            out = svc.refresh(
                db,
                client,
                refresh_token=form.get("refresh_token", ""),
                scope=form.get("scope"),
                audit=audit,
            )
        else:
            raise svc.OAuthError("unsupported_grant_type", "Unsupported grant_type.")
    except svc.OAuthError as e:
        # Keep what the failure changed: a spent code, a revoked grant.
        _audit(db, request, audit)
        db.commit()
        return _error(e)
    _audit(db, request, audit)
    db.commit()
    return JSONResponse(out, headers=_NO_STORE)


def _audit(db: Session, request: Request, events: list[svc.AuditEvent]) -> None:
    for ev in events:
        _emit_auth_event(
            db, account_id=ev.account_id, event_type=ev.event_type, request=request, meta=ev.meta
        )


@public_router.post("/oauth/revoke")
async def revoke(request: Request, db: Session = Depends(get_db)) -> Response:
    form = await _form(request)
    try:
        client = _client(db, request, form)
    except svc.OAuthError as e:
        return _error(e)
    svc.revoke_token(db, client, form.get("token", ""))
    db.commit()
    return Response(status_code=200, headers=_NO_STORE)


# ── Connected apps (OAuth side) ───────────────────────────────────────────────


class OAuthAppOut(BaseModel):
    id: UUID
    app_name: str
    verified: bool
    scopes: list[str]
    created_at: Any
    last_used_at: Any


def list_apps(db: Session, account_id: UUID) -> list[OAuthAppOut]:
    out = []
    for grant, client in svc.live_grants(db, account_id):
        name, verified = svc.display_name(client)
        out.append(
            OAuthAppOut(
                id=grant.id,
                app_name=name,
                verified=verified,
                scopes=grant.scopes.split(),
                created_at=grant.created_at,
                last_used_at=grant.last_used_at,
            )
        )
    return out


@router.delete("/apps/{grant_id}", status_code=204)
def disconnect_app(
    grant_id: UUID,
    request: Request,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    grant = db.execute(
        select(OAuthGrant).where(OAuthGrant.id == grant_id, OAuthGrant.account_id == account.id)
    ).scalar_one_or_none()
    if grant is None or grant.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Not found")
    svc.revoke_grant(db, grant)
    _emit_auth_event(
        db,
        account_id=account.id,
        event_type="oauth_app_disconnected",
        request=request,
        meta={"grant_id": str(grant.id)},
    )
    db.commit()
    return Response(status_code=204)
