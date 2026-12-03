"""Invite-code redemption + admin minting (friends-and-family signup gate).

`claim` is the single chokepoint: it redeems a code with one atomic
`UPDATE ... WHERE uses < max_uses ... RETURNING`, so two signups racing the
last use of a code can never both succeed (the same SKIP-LOCKED-style claim the
assessment queue uses). The raw code is hashed for lookup and never stored —
mint returns it exactly once.
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.models.account import generate_token, hash_token
from app.models.invite_code import InviteCode


def claim(db: Session, raw_code: str | None) -> InviteCode | None:
    """Atomically redeem a code. Returns the redeemed row, or None when the code
    is unknown / revoked / expired / exhausted. Runs in the caller's transaction
    so it commits (or rolls back) together with the account it gates."""
    code = (raw_code or "").strip()
    if not code:
        return None
    h = hash_token(code)
    now = datetime.now(UTC)
    row_id = db.execute(
        update(InviteCode)
        .where(
            InviteCode.code_hash == h,
            InviteCode.revoked_at.is_(None),
            InviteCode.uses < InviteCode.max_uses,
            or_(InviteCode.expires_at.is_(None), InviteCode.expires_at > now),
        )
        .values(uses=InviteCode.uses + 1)
        .returning(InviteCode.id)
    ).scalar_one_or_none()
    if row_id is None:
        return None
    row = db.get(InviteCode, row_id)
    if row is not None:
        db.refresh(row)  # the Core UPDATE bypassed the identity map; sync `uses`
    return row


def _usable(now: datetime):
    return (
        InviteCode.revoked_at.is_(None),
        InviteCode.uses < InviteCode.max_uses,
        or_(InviteCode.expires_at.is_(None), InviteCode.expires_at > now),
    )


def peek(db: Session, raw_code: str | None) -> InviteCode | None:
    """The code's row if it could be redeemed right now, without redeeming it.

    Used at /auth/request: the code is remembered on the magic token and only
    claimed at /auth/verify, once the requester has proved they own the
    mailbox. Otherwise anyone could use up an invite by requesting links for
    made-up addresses."""
    code = (raw_code or "").strip()
    if not code:
        return None
    return (
        db.query(InviteCode)
        .filter(InviteCode.code_hash == hash_token(code), *_usable(datetime.now(UTC)))
        .first()
    )


def claim_by_id(db: Session, code_id: UUID) -> bool:
    """Atomically redeem the code remembered on a magic token. Same single
    UPDATE ... WHERE uses < max_uses as `claim`, so the last use of a code
    cannot be taken twice. False when it is no longer usable."""
    row_id = db.execute(
        update(InviteCode)
        .where(InviteCode.id == code_id, *_usable(datetime.now(UTC)))
        .values(uses=InviteCode.uses + 1)
        .returning(InviteCode.id)
    ).scalar_one_or_none()
    return row_id is not None


def mint(
    db: Session,
    *,
    label: str,
    max_uses: int = 1,
    expires_at: datetime | None = None,
    grants_full_access: bool = False,
    created_by: UUID | None = None,
) -> tuple[InviteCode, str]:
    """Create a new invite code. Returns (row, raw_code). The raw code is shown
    to the admin exactly once — only its hash is persisted. Caller commits."""
    raw = generate_token()
    row = InviteCode(
        code_hash=hash_token(raw),
        label=(label or "").strip() or "unlabeled",
        max_uses=max(1, max_uses),
        expires_at=expires_at,
        grants_full_access=grants_full_access,
        created_by=created_by,
    )
    db.add(row)
    db.flush()  # assign id for the caller
    return row, raw


def revoke(db: Session, code_id: UUID) -> bool:
    """Revoke a code so it can no longer be claimed. Idempotent. Caller commits."""
    row = db.get(InviteCode, code_id)
    if row is None:
        return False
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
    return True
