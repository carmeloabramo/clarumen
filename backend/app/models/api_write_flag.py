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
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class APIWriteFlag(Base):
    """A user-controlled free-text field, persisted via a PUT/POST endpoint,
    matched a prompt-injection pattern at write time. The write succeeded
    regardless (flag-don't-block); this row is the audit signal that an
    admin will triage in /admin/moderation.

    `raw_value` is HTML-escaped at write time and truncated to 4000 chars,
    matching the agent_refusals.raw_input pattern (Round 3 P0 #14). The
    admin viewer renders this column in a <pre> block — never as HTML or
    markdown — so even pre-escape rows would render safely, but escaping
    at write time makes the persisted value defense-in-depth correct
    regardless of how a future viewer is wired.
    """

    __tablename__ = "api_write_flags"
    __table_args__ = (
        Index("ix_api_write_flags_account_id", "account_id"),
        Index("ix_api_write_flags_created_at", text("created_at DESC")),
        Index("ix_api_write_flags_status", "status"),
        CheckConstraint(
            "status IS NULL OR status IN ('reviewed', 'dismissed', 'escalated')",
            name="api_write_flags_status_check",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # ON DELETE SET NULL (was RESTRICT until 0158): RESTRICT made GDPR
    # erasure 500 for any flagged account. The live link nulls on account
    # deletion; `account_ref` below keeps the identifier for investigations.
    account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Permanent copy of the flagging account's id, set at INSERT time and
    # never nulled — the audit trail survives account erasure. No FK.
    account_ref: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    field_name: Mapped[str] = mapped_column(Text, nullable=False)
    raw_value: Mapped[str] = mapped_column(Text, nullable=False)
    matched_pattern: Mapped[str] = mapped_column(Text, nullable=False)
    # NULL = unreviewed; 'reviewed' | 'dismissed' | 'escalated' once triaged.
    # CHECK constraint enforced at the DB layer (see migration 0056).
    status: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # The admin who triaged. ON DELETE SET NULL so an admin's departure
    # doesn't lose the audit row.
    reviewed_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
