"""rate_limit_counters — Postgres-backed shared rate limiter (A5, cloud migration)

Revision ID: 0191
Revises: 0190
Create Date: 2026-08-15

Backs services/rate_limit.py, which moved from per-process in-memory deques to a
shared counter table so caps hold across the web + worker processes on Render.
Fixed-window counter: one row per (scope, key, window_start-epoch-second), the
count bumped by an atomic upsert. The window_start index serves the daily
sweep_expired() DELETE.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0191"
down_revision: str = "0190"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_counters",
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("window_start", sa.BigInteger(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("scope", "key", "window_start"),
    )
    # sweep_expired() filters on window_start alone (the PK leads with scope),
    # so give the reaper its own index.
    op.create_index(
        "ix_rate_limit_counters_window_start",
        "rate_limit_counters",
        ["window_start"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_rate_limit_counters_window_start", table_name="rate_limit_counters"
    )
    op.drop_table("rate_limit_counters")
