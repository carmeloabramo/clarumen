from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CoachSession(Base):
    __tablename__ = "coach_sessions"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    messages: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    phase: Mapped[str] = mapped_column(Text, nullable=False, default="chat")
    focus_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Human-readable handle shown in the chat header. Seeded server-side
    # from `focus_notes[:60]` at session create (migration 0062) and
    # editable from the UI. Nullable so pre-0062 rows render the i18n
    # "Untitled session" fallback rather than a blank.
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    synthesis: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Discriminates the synthesis JSONB shape so the frontend dispatches
    # cleanly without sniffing the JSON. 'directions' = the original
    # find-a-direction synthesis (cv_md/achievements_md/positioning_md);
    # 'offer_decision' = Phase 1 multi-offer support; 'promotion' = the
    # queued Phase 2. NULL until synthesis runs at least once.
    synthesis_kind: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    context: Mapped[str] = mapped_column(
        String(40), nullable=False, default="coach", server_default="coach"
    )
    # Bucket B B25 — per-session tone preference (migration 0103). NULL
    # produces the base-prompt behaviour (no extra directive block). The
    # three enum values are enforced at the DB layer by a CHECK
    # constraint; the agent's `_TONE_DIRECTIVES` dict is the matching
    # client-side source of truth.
    tone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Coach-memory fold watermark (migration 0224). `memory_folded_msgs` is
    # len(messages) at the last successful fold (NULL = never folded); the
    # session is due for a fold again once it has more messages than that, or
    # a synthesis the last fold didn't include. `memory_fold_failures` bounds
    # the daily sweep's retries. See `agents.coach_memory.fold_pending_sessions`.
    memory_folded_msgs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_folded_synthesis: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    memory_fold_failures: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # Composite index added by migration 0102 (Bucket B B9). Covers the
    # "current open coach session for this context" query at
    # `api/coach.py:130-131`. Its leading account_id also serves bare
    # `WHERE account_id = ?` lookups (there is no single-column index).
    __table_args__ = (
        Index(
            "ix_coach_sessions_account_status_context",
            "account_id", "status", "context",
        ),
        CheckConstraint(
            "context IN ('coach', 'career_base', 'offer_decision', 'promotion', "
            "'negotiation', 'role_fit')",
            name="ck_coach_sessions_context",
        ),
        CheckConstraint(
            "tone IS NULL OR tone IN ('facilitative', 'balanced', 'directive')",
            name="ck_coach_sessions_tone_enum",
        ),
    )

    @property
    def current_stage(self) -> str | None:
        """The GROW stage of the most recent assistant turn (one of
        goal / reality / options / will / other). Walks the messages
        JSONB backwards; returns None when no assistant turn exists or
        the latest assistant turn predates migration 0063 (no `stage`
        key on the dict). Read-only — set by the API when persisting a
        new assistant message via `parse_stage_sentinel`."""
        for m in reversed(self.messages or []):
            if isinstance(m, dict) and m.get("role") == "assistant":
                stage = m.get("stage")
                return stage if isinstance(stage, str) else None
        return None
