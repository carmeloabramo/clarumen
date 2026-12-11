"""Who may use the MCP server, and personal access tokens.

Access needs all of (decided 2026-12-11, ADR in docs/13-decisions.md):

1. the platform kill switch `platform_config.mcp_enabled` is on;
2. an admin ticked "MCP access" for the account (`accounts.mcp_access`);
3. the account is in good standing (`subscription_status == 'active'`);
4. it is not a demo account.

Plan and billing are deliberately not part of it. `may_use_mcp` is the one
place that decides; token creation and every MCP request call it, so unticking
the box or flipping the switch cuts access at once while keeping the tokens.

Tokens are `clm_` + 32 random bytes (urlsafe base64). Only the SHA-256 is
stored, like `magic_tokens`.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.mcp_token import MCPToken
from app.models.platform import PlatformConfig

TOKEN_PREFIX = "clm_"
#: Scopes a personal token may carry in Phase 0. `jobs:write` adds jobs and so
#: spends the account's job allowance; the Settings copy says so.
#: `profile:write` (Phase 1a) saves notes and outside test results.
SCOPES: tuple[str, ...] = ("profile:read", "profile:write", "jobs:read", "jobs:write")
MAX_ACTIVE_TOKENS = 10
#: `last_used_at` is bumped at most this often per token, so a busy agent does
#: not write the row on every call (same idea as auth_sessions.last_seen_at).
LAST_USED_DEBOUNCE = timedelta(seconds=60)


class TokenLimitReached(Exception):
    pass


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def mcp_enabled(db: Session) -> bool:
    row = db.get(PlatformConfig, 1)
    return bool(row and row.mcp_enabled)


def may_use_mcp(db: Session, account: Account) -> bool:
    return (
        mcp_enabled(db)
        and bool(account.mcp_access)
        and account.subscription_status == "active"
        and not account.is_demo
    )


def normalise_scopes(requested: list[str] | None) -> str:
    """Known scopes only, in canonical order. None or empty = all of them."""
    wanted = set(requested or SCOPES)
    unknown = wanted - set(SCOPES)
    if unknown:
        raise ValueError(f"unknown scopes: {sorted(unknown)}")
    return " ".join(s for s in SCOPES if s in wanted)


def active_tokens(db: Session, account_id) -> list[MCPToken]:
    return list(
        db.execute(
            select(MCPToken)
            .where(MCPToken.account_id == account_id, MCPToken.revoked_at.is_(None))
            .order_by(MCPToken.created_at.desc())
        ).scalars()
    )


def issue_token(
    db: Session, account: Account, *, name: str, scopes: list[str] | None = None
) -> tuple[MCPToken, str]:
    """Create a token and return (row, raw token). The raw token is never
    stored and cannot be shown again. The caller commits."""
    scope_str = normalise_scopes(scopes)
    count = db.execute(
        select(func.count())
        .select_from(MCPToken)
        .where(MCPToken.account_id == account.id, MCPToken.revoked_at.is_(None))
    ).scalar_one()
    if count >= MAX_ACTIVE_TOKENS:
        raise TokenLimitReached()
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    row = MCPToken(
        account_id=account.id,
        name=name.strip()[:80],
        token_hash=hash_token(raw),
        token_prefix=raw[:12],
        scopes=scope_str,
    )
    db.add(row)
    db.flush()
    return row, raw


def resolve_token(db: Session, raw: str) -> tuple[MCPToken, Account] | None:
    """The live token and its account, or None when the token is unknown,
    revoked, or its account may not use MCP right now. Bumps `last_used_at`
    (debounced) and commits that bump."""
    if not raw or not raw.startswith(TOKEN_PREFIX):
        return None
    row = db.execute(
        select(MCPToken).where(MCPToken.token_hash == hash_token(raw))
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        return None
    account = db.get(Account, row.account_id)
    if account is None or not may_use_mcp(db, account):
        return None
    now = datetime.now(UTC)
    if row.last_used_at is None or now - row.last_used_at >= LAST_USED_DEBOUNCE:
        row.last_used_at = now
        db.commit()
    return row, account
