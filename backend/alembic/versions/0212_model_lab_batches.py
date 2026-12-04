"""model lab batches (test-suite runs across up to 3 models)

Revision ID: 0212
Revises: 0211
Create Date: 2026-12-04

Admin -> Model lab -> Test suites runs the built-in made-up test cases
(`app/model_lab_fixtures/`) through up to three models in one go. One
`model_lab_batches` row per batch; each case is one `model_lab_runs` row
linked by `batch_id` (CASCADE: deleting a batch deletes its case rows) and
named by `case_id`. `preferred_model` records which model's answer the admin
picked as best for that case (the A/B verdict). Forward-only in production;
downgrade drops the table and columns for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0212"
down_revision: str | None = "0211"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_lab_batches",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("models", postgresql.JSONB, nullable=False),
        sa.Column("case_ids", postgresql.JSONB, nullable=False),
        sa.Column("temperature", sa.Float, nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'done', 'interrupted')", name="ck_model_lab_batches_status"
        ),
    )
    op.create_index("ix_model_lab_batches_created_at", "model_lab_batches", ["created_at"])
    op.add_column(
        "model_lab_runs",
        sa.Column(
            "batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("model_lab_batches.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column("model_lab_runs", sa.Column("case_id", sa.String(80), nullable=True))
    op.add_column("model_lab_runs", sa.Column("preferred_model", sa.String(200), nullable=True))
    op.create_index("ix_model_lab_runs_batch_id", "model_lab_runs", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_model_lab_runs_batch_id", table_name="model_lab_runs")
    op.drop_column("model_lab_runs", "preferred_model")
    op.drop_column("model_lab_runs", "case_id")
    op.drop_column("model_lab_runs", "batch_id")
    op.drop_index("ix_model_lab_batches_created_at", table_name="model_lab_batches")
    op.drop_table("model_lab_batches")
