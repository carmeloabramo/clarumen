"""What users save from outside the app's own forms (migration 0291).

The capture layer's two durable stores (MCP plan, Phase 1a, PR 4):

- `user_notes`: anything the user wants Clarumen to keep about their career,
  saved from their own AI over MCP, from the app, and later from the coach.
  With `job_id` set it is a note on that job's timeline. Kept until the user
  deletes it (owner decision 2026-12-11).
- `external_test_results`: results of tests taken outside Clarumen (a
  CliftonStrengths report, an online assessment from an employer, a language
  certificate), shown under "Other test results" on the personality page.

Both CASCADE with the account; a job note goes with its job. Each save also
stages a short profile signal (services/profile_signals.py) so the nightly
pass learns from it; the row here is what lasts.
"""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class UserNote(Base):
    __tablename__ = "user_notes"
    __table_args__ = (
        Index("ix_user_notes_account_created", "account_id", "created_at"),
        Index("ix_user_notes_job", "job_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    #: "app" | "mcp" | "coach"
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    #: The name the user gave the token ("Claude Desktop"), for MCP saves.
    client_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ExternalTestResult(Base):
    __tablename__ = "external_test_results"
    __table_args__ = (
        Index("ix_external_test_results_account_created", "account_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    test_name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(120), nullable=True)
    taken_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    #: Optional named scores, e.g. {"Strategic": 1, "Achiever": 2}. Flat,
    #: at most 50 keys, values are numbers or short strings.
    scores: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    client_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
