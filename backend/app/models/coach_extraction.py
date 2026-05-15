from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text, func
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
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    coach_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("coach_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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
    soft_suggestion: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(nullable=True)

    coach_session: Mapped[CoachSession] = relationship(CoachSession)
