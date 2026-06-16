from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ModerationLabel(Base):
    """An admin verdict on a flagged case, captured as guardrail training data
    (migration 0171, docs/13-decisions.md 2026-06-16).

    One generic row across every flag source. `verdict` is `safe` (the
    guardrail false-positived) or `unsafe` (confirmed). The row denormalises
    a `excerpt` (+ `prior_turn` for off-topic conversational context) snapshot
    so the corpus is stable against later edits/deletes of the source row.

    A label is training fodder, not a forensics record: `account_id` is FK
    CASCADE so labels (and their text snapshots) disappear with the account on
    GDPR Art. 17 erasure rather than lingering anonymised. Snapshots are
    already HTML-escaped at their source write paths.
    """

    __tablename__ = "moderation_labels"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # Which flag surface the label came from. CHECK-enforced at the DB layer
    # (migration 0171); the list leaves room for a future 'distress' value.
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    # The originating row id (AgentRefusal / APIWriteFlag / AuthEvent). NULL
    # only for a future ephemeral source; the unique index is partial on
    # source_id IS NOT NULL.
    source_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    # The guardrail this label trains: topic_classifier / injection_filter /
    # output_filter / spend_anomaly (CHECK-enforced).
    guardrail: Mapped[str] = mapped_column(Text, nullable=False)
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    prior_turn: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=True,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "source_type IN ('off_topic_refusal', 'api_write_flag', "
            "'output_flag', 'spend_anomaly')",
            name="ck_moderation_labels_source_type",
        ),
        CheckConstraint(
            "guardrail IN ('topic_classifier', 'injection_filter', "
            "'output_filter', 'spend_anomaly')",
            name="ck_moderation_labels_guardrail",
        ),
        CheckConstraint(
            "verdict IN ('safe', 'unsafe')",
            name="ck_moderation_labels_verdict",
        ),
        # Partial unique (source_type, source_id) WHERE source_id IS NOT NULL
        # and the corpus index — both created with postgresql_where in
        # migration 0171; declared here for metadata completeness.
        Index(
            "uq_moderation_labels_source",
            "source_type",
            "source_id",
            unique=True,
            postgresql_where="source_id IS NOT NULL",
        ),
        Index(
            "ix_moderation_labels_corpus",
            "guardrail",
            "verdict",
            "created_at",
        ),
    )
