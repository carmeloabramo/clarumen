"""An action a human coach set for a client after a session (migration 0205).

The between-session thread: the coach writes one to three concrete next
steps, the client sees them on Home and marks each done or dropped, and the
AI coach — which the client talks to between sessions — knows they exist and
checks in on them (agents/coach.py::_practitioner_actions_block).

Deliberately a separate table from `coach_commitments`: those are captured
by the AI from the client's own words at session close, need a coach
session id, and allow one open row per context. These are written by another
person, and a coach may set several.

`text` is another person's writing that ends up in the client's AI-coach
prompt, so it is screened at write time (the injection filter refuses it)
and enveloped as data when rendered into the prompt.

`practitioner_account_id` and `client_account_id` duplicate what the link
already holds, on purpose: the client's "my actions" query and both account
cascades work without a join, and a row can never outlive either account.
"""
from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

ACTION_STATUSES = ("open", "done", "dropped")


class PractitionerAction(Base):
    __tablename__ = "practitioner_actions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open','done','dropped')", name="ck_practitioner_actions_status"
        ),
        # Serves the client's Home list and the AI-coach block: open actions
        # for this account.
        Index("ix_practitioner_actions_client_status", "client_account_id", "status"),
        Index("ix_practitioner_actions_link", "link_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    link_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("practitioner_links.id", ondelete="CASCADE"),
        nullable=False,
    )
    practitioner_account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # What the coach asked for. Plain text, capped, screened at write time.
    text: Mapped[str] = mapped_column(Text, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="open", server_default="open"
    )
    # The client's optional word on how it went. Shown to the coach — the
    # client writes it knowing that — and capped.
    client_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
