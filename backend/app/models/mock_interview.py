"""Mock-interview session + turns (Bucket A A18).

Text-only MVP: JD + master CV slot context → 3 STAR-suitable questions →
per-question feedback. See migration 0097 for the schema rationale and
the free-tier 1-per-lifetime quota decision.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MockInterviewSession(Base):
    __tablename__ = "mock_interview_sessions"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Optional — a future "free-form practice" flow may create sessions
    # without a JD context. For UAT every session is tied to a job.
    job_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    current_question_idx: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    language: Mapped[str] = mapped_column(
        String(5), nullable=False, default="en", server_default="en"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'completed', 'abandoned')",
            name="ck_mock_interview_sessions_status",
        ),
        Index(
            "ix_mock_interview_sessions_account_created",
            "account_id",
            text("created_at DESC"),
        ),
    )


class MockInterviewTurn(Base):
    __tablename__ = "mock_interview_turns"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("mock_interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    idx: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Free-form JSONB carries the feedback shape returned by the
    # interview_mock_feedback prompt. Fields today: star_completeness,
    # recruiter_readback, gaps, narrative. Score has its own column for
    # cheap per-session aggregates.
    feedback_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("session_id", "idx", name="uq_mock_interview_turns_session_idx"),
        CheckConstraint("idx >= 0 AND idx <= 10", name="ck_mock_interview_turns_idx"),
        CheckConstraint(
            "score IS NULL OR (score >= 1 AND score <= 5)",
            name="ck_mock_interview_turns_score",
        ),
    )
