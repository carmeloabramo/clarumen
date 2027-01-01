"""Settings -> Connected apps: personal access tokens for the MCP server.

Phase 0, PR 2 of the MCP plan. A token lets one outside client (Claude
Desktop or Code, an agent such as Hermes, a scheduled routine) read and add to
this account's Clarumen data over MCP, within its scopes. Shown once on
creation, revocable at any time.

Creating a token needs MCP access (`services.mcp_auth.may_use_mcp`). Listing
and revoking do not: a user whose access was switched off can still see and
remove what they created. Both writes are audited in `auth_events`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event
from app.api.deps import current_account
from app.api.oauth import OAuthAppOut, list_apps
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.models.mcp_token import MCPToken
from app.services import mcp_auth

router = APIRouter(prefix="/connected-apps", tags=["connected-apps"])


class TokenOut(BaseModel):
    id: UUID
    name: str
    token_prefix: str
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None


class ConnectedAppsOut(BaseModel):
    #: True when this account may use MCP right now. The Settings panel only
    #: shows the create button when it is.
    available: bool
    scopes: list[str]
    tokens: list[TokenOut]
    #: Apps connected through the consent screen (OAuth, 0293).
    oauth_apps: list[OAuthAppOut] = []
    #: The connector address when API_BASE_URL is set. None = same origin as the
    #: web app, which the browser works out itself.
    mcp_endpoint: str | None = None


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[str] | None = None


class TokenCreated(TokenOut):
    #: The raw token. Returned once, never stored, never shown again.
    token: str


def _out(row: MCPToken) -> TokenOut:
    return TokenOut(
        id=row.id,
        name=row.name,
        token_prefix=row.token_prefix,
        scopes=row.scopes.split(),
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )


def _mcp_endpoint() -> str | None:
    base = settings.api_base_url.rstrip("/")
    return f"{base}/mcp" if base else None


@router.get("", response_model=ConnectedAppsOut)
def list_connected_apps(
    account: Account = Depends(current_account), db: Session = Depends(get_db)
) -> ConnectedAppsOut:
    return ConnectedAppsOut(
        available=mcp_auth.may_use_mcp(db, account),
        scopes=list(mcp_auth.SCOPES),
        tokens=[_out(t) for t in mcp_auth.active_tokens(db, account.id)],
        oauth_apps=list_apps(db, account.id),
        mcp_endpoint=_mcp_endpoint(),
    )


@router.post("/tokens", response_model=TokenCreated, status_code=201)
def create_token(
    body: TokenCreate,
    request: Request,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> TokenCreated:
    if not mcp_auth.may_use_mcp(db, account):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "mcp_not_available",
                "message": "Connected apps are not on for this account.",
            },
        )
    try:
        row, raw = mcp_auth.issue_token(db, account, name=body.name, scopes=body.scopes)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except mcp_auth.TokenLimitReached as e:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "token_limit",
                "message": (
                    f"You can have up to {mcp_auth.MAX_ACTIVE_TOKENS} tokens. Revoke one first."
                ),
            },
        ) from e
    _emit_auth_event(
        db,
        account_id=account.id,
        event_type="mcp_token_created",
        request=request,
        meta={"token_id": str(row.id), "name": row.name, "scopes": row.scopes},
    )
    db.commit()
    db.refresh(row)
    return TokenCreated(**_out(row).model_dump(), token=raw)


@router.delete("/tokens/{token_id}", status_code=204)
def revoke_token(
    token_id: UUID,
    request: Request,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    row = db.get(MCPToken, token_id)
    if row is None or row.account_id != account.id:
        raise HTTPException(status_code=404, detail="Token not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        _emit_auth_event(
            db,
            account_id=account.id,
            event_type="mcp_token_revoked",
            request=request,
            meta={"token_id": str(row.id), "name": row.name},
        )
        db.commit()
    return Response(status_code=204)
