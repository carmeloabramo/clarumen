"""home redesign data layer — mood_logs, weekly_reflections, accounts.last_home_at

Revision ID: 0039
Revises: 0038
Create Date: 2026-05-14

Three additive changes powering the home page redesign around the
momentum / motivation / mood pillars. See docs/13-decisions.md
(2026-05-14, home redesign) for the rationale.

- mood_logs: per-day 1-5 energy score + optional one-line note.
  History indexed by (account_id, created_at desc) for the 14-day
  sparkline read path. One row per day per account is the client-side
  invariant; backend allows multiple via UPSERT-on-day in the POST
  endpoint.
- weekly_reflections: one row per ISO week per account (UNIQUE
  account_id, week_start). week_start is the Monday DATE.
- accounts.last_home_at: touched on every /home-summary call; powers
  the "since last visit" delta computations.

Forward-only. Downgrade drops both tables and the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mood_logs",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("score BETWEEN 1 AND 5", name="ck_mood_logs_score_range"),
    )
    op.create_index(
        "ix_mood_logs_account_created",
        "mood_logs",
        ["account_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "weekly_reflections",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "account_id", "week_start", name="uq_weekly_reflections_account_week"
        ),
    )

    op.add_column(
        "accounts",
        sa.Column("last_home_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("accounts", "last_home_at")
    op.drop_table("weekly_reflections")
    op.drop_index("ix_mood_logs_account_created", table_name="mood_logs")
    op.drop_table("mood_logs")
