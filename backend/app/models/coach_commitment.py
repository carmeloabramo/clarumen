from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.coach_session import CoachSession


class CoachCommitment(Base):
    """Structured next-step captured at coach session close (C-P1-10).

    Extracted by `agents.coach_commitment.capture_commitment` from the
    closing session's user turns, best-effort — a failed capture never
    blocks the close path. Injected into the next session's system
    blocks (see `agents.coach._commitment_block`) so the opening ritual
    can fold "you committed to X — how did it go?" into the
    session-contracting question.

    Lifecycle: 'open' → 'superseded' (a newer commitment was captured
    for the same account/context) or 'reviewed' (written by
    POST /coach/commitments/{id}/review since migration 0201 — the Home
    check-in; `review_kind` / `review_note` carry the answer). "At most one open row
    per (account, context)" is enforced at the application level by
    supersede-then-insert inside one transaction — deliberately NOT a
    partial unique index, because the test suite runs on SQLite where
    a `postgresql_where` index would silently not be enforced.
    """

    __tablename__ = "coach_commitments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open','superseded','reviewed')",
            name="coach_commitments_status_check",
        ),
        CheckConstraint(
            "review_kind IS NULL OR review_kind IN ('done','partial','dropped')",
            name="coach_commitments_review_kind_check",
        ),
        # Serves the injection query: open commitment for (account, context).
        Index(
            "ix_coach_commitments_account_context_status",
            "account_id",
            "context",
            "status",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Indexed for the double-close idempotency check in capture_commitment.
    coach_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("coach_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # One of the `coach_sessions.context` values. No CHECK — same
    # rationale as coach_memory (0067): the coach_sessions check already
    # pins the set; mirroring it would couple every new context to a
    # migration here.
    context: Mapped[str] = mapped_column(String(40), nullable=False)
    next_step: Mapped[str] = mapped_column(Text, nullable=False)
    # due / obstacle / accountability hold the candidate's own words
    # ("by Friday", "the quarterly review might eat the week") — they
    # are coach-facing recall, not machine-parsed dates.
    due: Mapped[str | None] = mapped_column(Text, nullable=True)
    obstacle: Mapped[str | None] = mapped_column(Text, nullable=True)
    accountability: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")
    # Migration 0201 (plan Step 1): the candidate's answer to "how did it
    # go?", captured on Home one screen earlier than the coach would ask.
    # done | partial | dropped, plus their own words. A reviewed row is no
    # longer `open`, so `_commitment_block` stops asking — no prompt change.
    review_kind: Mapped[str | None] = mapped_column(String(10), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(nullable=True)

    coach_session: Mapped[CoachSession] = relationship(CoachSession)
