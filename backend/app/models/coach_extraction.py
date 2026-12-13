from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.coach_session import CoachSession


class CoachExtractionProposal(Base):
    """A single change proposal extracted by the coach_extractor agent from a
    coach session. The user reviews each proposal in the CoachProposalsReview
    UI and accepts/rejects per-item — there is intentionally no "Accept all".

    Phase 1: target_table = 'career_roles', field = 'summary_bullets'.
    Phase 2 will extend to achievements + positioning under the same shape.
    """

    __tablename__ = "coach_extraction_proposals"
    __table_args__ = (
        CheckConstraint(
            "intent IN ('add','refine','remove')", name="coach_extraction_proposals_intent_check"
        ),
        CheckConstraint(
            "status IN ('pending','accepted','rejected','expired')",
            name="coach_extraction_proposals_status_check",
        ),
        CheckConstraint(
            "source IN ('extractor', 'user_saved', 'tidy')",
            name="coach_extraction_proposals_source_check",
        ),
        Index("ix_coach_extraction_proposals_account_status", "account_id", "status"),
        Index("ix_coach_extraction_proposals_session", "coach_session_id"),
        Index(
            "uq_coach_extraction_user_saved_pending",
            "coach_session_id",
            "source_message_index",
            "target_table",
            unique=True,
            postgresql_where=text(
                "status = 'pending' AND source = 'user_saved' "
                "AND source_message_index IS NOT NULL"
            ),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    coach_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("coach_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_table: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    field: Mapped[str] = mapped_column(String(40), nullable=False)
    intent: Mapped[str] = mapped_column(String(10), nullable=False)
    target_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    proposed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    previous_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_message_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    # Origin discriminator (migration 0064). 'extractor' = produced by the
    # coach_extractor agent; 'user_saved' = produced by the inline
    # "save this insight" endpoint. The extractor's bulk-DELETE sweep in
    # /coach/sessions/{id}/extract filters on source='extractor' so
    # user-saved insights survive re-extraction. Partial UNIQUE index
    # on (coach_session_id, source_message_index, target_table) for
    # status='pending' AND source='user_saved' enforces save-insight
    # idempotency at the DB layer.
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="extractor", server_default="extractor"
    )
    soft_suggestion: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(nullable=True)

    coach_session: Mapped[CoachSession] = relationship(CoachSession)
