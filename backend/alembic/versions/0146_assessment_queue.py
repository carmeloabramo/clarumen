"""assessment_queue table — durable work queue for job assessments

Revision ID: 0146
Revises: 0145
Create Date: 2026-06-06

Stage 0 of the assessment-throughput design (docs/13-decisions.md,
2026-06-06): move assessment work off FastAPI BackgroundTasks onto a
Postgres-native queue claimed with FOR UPDATE SKIP LOCKED by a
dedicated worker container.

Design points:
- Separate narrow table instead of more columns on `jobs`: the hot
  claiming path locks small rows, not the wide jobs row (raw_text +
  JSONB blobs), and workers don't contend with user-facing UPDATEs.
- `jobs.assessment_status` stays as the UI read model, mirrored by the
  worker in the same transaction as queue-state writes.
- `lease_until` is a visibility timeout: a worker that dies leaves an
  expired lease for the reaper to re-queue — replaces the
  startup-only orphan sweep.
- Partial indexes keep the claim scan proportional to the backlog and
  the reaper scan proportional to in-flight work, not table size.

Expand/contract: this migration only adds the queue alongside the
existing columns. The worker cutover (same Stage 0) flips writers; a
later contract migration can drop `jobs.assessment_started_at` once
the lease owns recovery in production.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0146"
down_revision: str | None = "0145"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assessment_queue",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,  # one live queue row per job
        ),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("state", sa.String(16), nullable=False, server_default="pending"),
        # Interactive requests (a deliberate Refresh click) outrank
        # burst-pasted batches in the claim ORDER BY.
        sa.Column("priority", sa.Integer, nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer, nullable=False, server_default="3"),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.Text, nullable=True),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column(
            "enqueued_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'running', 'succeeded', 'failed')",
            name="ck_assessment_queue_state",
        ),
    )

    # Claim scan: only claimable rows live in the index, so its size
    # tracks the backlog, not the table.
    op.create_index(
        "ix_aq_claimable",
        "assessment_queue",
        ["account_id", "enqueued_at"],
        postgresql_where=sa.text("state = 'pending'"),
    )
    # Reaper scan: expired leases among in-flight rows (bounded by the
    # global concurrency ceiling, so this index stays tiny).
    op.create_index(
        "ix_aq_running_lease",
        "assessment_queue",
        ["lease_until"],
        postgresql_where=sa.text("state = 'running'"),
    )

    # Backfill: every job currently awaiting or (apparently) running an
    # assessment gets a queue row. `running` maps to `pending` with no
    # lease — at migrate time the old BackgroundTasks process is gone,
    # so anything still marked running is an orphan the worker should
    # simply re-run. Terminal rows are not enqueued.
    op.get_bind().execute(
        sa.text(
            """
            INSERT INTO assessment_queue (id, job_id, account_id, state, enqueued_at)
            SELECT gen_random_uuid(), j.id, j.account_id, 'pending', j.created_at
            FROM jobs j
            WHERE j.assessment_status IN ('pending', 'running')
            ON CONFLICT (job_id) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.drop_index("ix_aq_running_lease", table_name="assessment_queue")
    op.drop_index("ix_aq_claimable", table_name="assessment_queue")
    op.drop_table("assessment_queue")