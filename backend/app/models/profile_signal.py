from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, String, func
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ProfileSignal(Base):
    """One thing worth learning from, written by a feature outside the coach
    (migration 0226).

    The cheap half of the cross-tab loop: features write these
    deterministically, with no LLM, through `services.profile_signals.record`.
    The nightly consolidation pass reads unconsumed rows per account, folds
    them into memory edits and suggestions the user confirms, and stamps
    `consumed_at`. Retention sweeps the table (services/retention.py).

    Not part of any practitioner sharing scope: like coach memory, it is
    excluded by construction (nothing in services/practice.py reads it).
    """

    __tablename__ = "profile_signals"
    __table_args__ = (
        Index(
            "ix_profile_signals_pending",
            "account_id",
            "created_at",
            postgresql_where=sa_text("consumed_at IS NULL"),
        ),
        Index("ix_profile_signals_source", "account_id", "kind", "source_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Which feature wrote it: 'jobs', 'assessment', 'mock_interview', 'coach'.
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    # The row it is about (job id, mock session id, proposal id). Not a FK:
    # a signal may outlive the job it describes until it is consumed.
    source_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    # One of services.profile_signals.KINDS.
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
    consumed_at: Mapped[datetime | None] = mapped_column(nullable=True)
