"""Auth session ORM model (Bucket B B4).

Server-side session record. The `ja_session` cookie carries a signed
`session_id` (uuid) referencing this table; the previous v1 cookie
carried `account_id` directly. Together with the salt bump to
``account-session-v2`` in ``app/services/session.py``, that move
unlocks per-session revocation, idle timeout, and a real "logout
everywhere" lever without breaking ``SESSION_SECRET`` for the rest of
the user base.

Pairs with the ``auth_events`` audit table from PR 4 / migration 0095:
session lifecycle (`session_created`, `session_revoked`,
`session_revoked_all`) emits an ``auth_events`` row keyed by the same
``account_id`` so the timeline is reconstructable from a single index
scan.

Retention: revoked sessions stay in the table for the same 90-day
window as ``auth_events`` (a separate cleanup task — not yet scheduled).
ON DELETE CASCADE on ``account_id`` ensures Art. 17 erasure wipes
session rows alongside the account.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ua: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip: Mapped[str | None] = mapped_column(INET, nullable=True)
    # Set on a session opened INTO a demo account from an admin session
    # (migration 0207); points back at that admin session so "Exit demo" can
    # return to it. NULL for every ordinary session.
    demo_parent_session_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("auth_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_auth_sessions_revoked_after_created",
        ),
        Index("ix_auth_sessions_account_created", "account_id", text("created_at DESC")),
        Index("ix_auth_sessions_last_seen", "last_seen_at"),
    )
