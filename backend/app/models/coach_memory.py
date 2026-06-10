from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CoachMemory(Base):
    """Rolling LLM-distilled digest of past coach sessions per
    (account_id, context). One row per account/context pair; compacted
    on each session close via `agents.coach_memory.compact_coach_memory`.

    Injected into the coach system blocks as a separate cached block
    after the strategy block — see `agents.coach._build_system`. NOT
    folded into `_strategy_context` because the strategy block is
    context-independent by contract (the comment block around line 449
    of `agents/__init__.py` calls this out explicitly)."""

    __tablename__ = "coach_memory"
    # Declaration-only: the unique (account_id, context) index exists in
    # the DB since migration 0067 (created as a unique INDEX, not a named
    # constraint — declared the same way here). Compaction upserts and
    # the planned '_core' sentinel context (Batch 8) both lean on it.
    __table_args__ = (
        Index("uq_coach_memory_account_context", "account_id", "context", unique=True),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # One of the `coach_sessions.context` values. Per-context isolation
    # is deliberate — a promotion conversation's digest should not
    # pollute an offer_decision prompt. Cross-context "universal memory"
    # is a future question (Phase 1.7+).
    context: Mapped[str] = mapped_column(String(40), nullable=False)
    digest_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Closed coach_sessions already folded into the current digest_md.
    # Compaction is idempotent — skip if the closing session's id is
    # already in this list.
    source_session_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # Reported output tokens at last compaction. Recorded for ops
    # visibility (this block flows into every coach turn — budget
    # impact scales with size).
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
