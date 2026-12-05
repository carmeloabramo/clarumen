from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy import text as sa_text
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
    # DEPRECATED since migration 0193 — superseded by `coach_memory_entries`.
    # Retained (not dropped) because it is the backfill source and because
    # production is forward-only: an old instance mid-rollout may still write
    # here. Nothing READS it after 0193. Drop in a later contract migration once
    # no deployed image references it.
    digest_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Closed coach_sessions already folded into the current digest_md.
    # Compaction is idempotent — skip if the closing session's id is
    # already in this list.
    source_session_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # Entries-era idempotency list (migration 0193). Deliberately SEPARATE from
    # `source_session_ids` above rather than reusing it.
    #
    # During the 0193 rollout, `alembic upgrade head` runs as Render's
    # preDeployCommand — so the migration commits while OLD instances are still
    # serving. An old instance closing a session in that window folds it the old
    # way and appends to `source_session_ids`. If the new compactor shared that
    # list it would see the session as already-folded and never write its content
    # into `coach_memory_entries` — permanent silent loss. Backfilled as a copy
    # of `source_session_ids`, then the two diverge and only this one gates the
    # entry-based path.
    entry_source_session_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    # Reported output tokens at last compaction. Recorded for ops
    # visibility (this block flows into every coach turn — budget
    # impact scales with size).
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CoachMemoryEntry(Base):
    """One discrete coach-memory fact, replacing the prose blob in
    `CoachMemory.digest_md` (migration 0193).

    Modelled on Hermes Agent's memory: explicit per-layer budgets and granular
    add/replace/remove, rather than regenerating one document each time. The old
    design rewrote the whole digest on every session close, which meant (a) a
    truncated response silently corrupted it and (b) it grew without bound.
    Entries make the compactor's edits addressable, and make the size limit
    something we enforce rather than something `max_tokens` imposes by accident.

    It also unblocks the roadmap's "AI memory UX layer" — forget / pin / edit
    controls were blocked precisely because the digest column was one opaque
    blob (docs/09-roadmap.md:884).

    Rendering order is `(created_at, id)` and that is load-bearing, not
    cosmetic: `agents/coach._memory_block` ships these as a system block carrying
    `cache_control: {"type": "ephemeral"}`, so a non-deterministic order would
    reshuffle the block and bust the prompt cache on every coach turn.
    """

    __tablename__ = "coach_memory_entries"
    __table_args__ = (
        Index("ix_coach_memory_entries_account_context", "account_id", "context"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Mirrors CoachMemory.context, including the '_core' sentinel. Denormalised
    # onto the entry (rather than FK'ing the container) so the read path in
    # _memory_block is a single indexed query per (account, context).
    context: Mapped[str] = mapped_column(String(40), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Hermes's "user-locked". The compactor may never replace or remove a pinned
    # entry, and pinned text still counts against the budget — so a user who
    # pins everything gets a refused compaction, not a silent eviction of the
    # thing they pinned. No UI writes this yet; the column is the primitive the
    # deferred memory-UX layer needs.
    pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Which closed sessions contributed to this entry. Per-entry provenance,
    # unlike the container row's whole-digest list.
    source_session_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    # When the fact was last confirmed (migration 0225): the source session's
    # last-activity date for compactor writes, the day of the edit for user
    # writes. Shown to the coach as "(as of Nov 2026)".
    observed_at: Mapped[date] = mapped_column(
        Date, nullable=False, default=date.today, server_default=sa_text("CURRENT_DATE")
    )
    # When a time-bound fact stops being true (an interview date, an offer
    # deadline). Set only by the compactor; past it the entry is marked EXPIRED
    # for the compactor to rewrite or remove. A user text edit clears it.
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
