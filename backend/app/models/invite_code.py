"""Signup invite code (friends-and-family gate, migration 0174).

Only the sha256 `code_hash` is stored — the raw code is shown once at mint
(`services/invites.py`) and never persisted, the same hash-at-rest pattern as
`MagicToken`. A code is valid when not revoked, not expired, and
`uses < max_uses`. Redemption bumps `uses` atomically in `invites.claim` so
concurrent signups can't over-spend a single-use code.
"""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class InviteCode(Base):
    __tablename__ = "invite_codes"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    # Human label so the admin knows who/what a code is for ("Aunt Mary",
    # "family batch"). Never the raw code.
    label: Mapped[str] = mapped_column(Text, nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    uses: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Migration 0209: the redeeming account is marked `billing_exempt` at its
    # first sign-in (full features, never billed). Beta-tester codes.
    grants_full_access: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("max_uses >= 1", name="ck_invite_codes_max_uses"),
        CheckConstraint("uses >= 0 AND uses <= max_uses", name="ck_invite_codes_uses"),
    )
