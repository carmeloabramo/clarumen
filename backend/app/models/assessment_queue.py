from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AssessmentQueue(Base):
    """Durable work queue for job assessments (migration 0146).

    Stage 0 of the throughput design (decisions log 2026-06-06): a
    narrow claiming surface separate from the wide `jobs` row. Workers
    claim with FOR UPDATE SKIP LOCKED (services/assessment_queue.py);
    `jobs.assessment_status` remains the UI read model, mirrored in
    the same transaction as queue-state writes.

    `lease_until` is a visibility timeout: a worker that dies leaves
    an expired lease; the reaper re-queues it (or fails it once
    `attempts` reaches `max_attempts`).
    """

    __tablename__ = "assessment_queue"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,  # one live queue row per job
    )
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )

    state: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    # Interactive requests (a deliberate Refresh click) outrank
    # burst-pasted batches in the claim ORDER BY.
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")

    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    enqueued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "state IN ('pending', 'running', 'succeeded', 'failed')",
            name="ck_assessment_queue_state",
        ),
        # Partial indexes (created with postgresql_where in migration
        # 0146): ix_aq_claimable on (account_id, enqueued_at) WHERE
        # state='pending', ix_aq_running_lease on (lease_until) WHERE
        # state='running'. Declared here for metadata completeness.
        Index(
            "ix_aq_claimable",
            "account_id",
            "enqueued_at",
            postgresql_where="state = 'pending'",
        ),
        Index(
            "ix_aq_running_lease",
            "lease_until",
            postgresql_where="state = 'running'",
        ),
    )
