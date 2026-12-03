""""Would you pay?" answer from a free beta user who hit an allowance (migration 0209).

Shown in place of the upgrade prompt while prices are hidden (`SHOW_PRICES`
false): the moment someone runs out of the free allowance is the moment they
can best say whether they'd pay to keep going. Read in Admin -> Feedback.
"""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class PaySurveyResponse(Base):
    __tablename__ = "pay_survey_responses"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Which allowance ran out (quotas.QuotaKind), or NULL if asked elsewhere.
    trigger_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    answer: Mapped[str] = mapped_column(String(8), nullable=False)  # yes | maybe | no
    price_eur_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # "Would you want Clarumen to find matching jobs for you?" (migration 0211).
    # Optional demand test for a job feed; NULL = not answered.
    wants_job_matches: Mapped[str | None] = mapped_column(String(8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("answer IN ('yes', 'maybe', 'no')", name="ck_pay_survey_answer"),
        CheckConstraint(
            "price_eur_month IS NULL OR (price_eur_month >= 0 AND price_eur_month <= 1000)",
            name="ck_pay_survey_price",
        ),
        CheckConstraint(
            "wants_job_matches IS NULL OR wants_job_matches IN ('yes', 'maybe', 'no')",
            name="ck_pay_survey_wants_job_matches",
        ),
    )
