"""achievements + positioning_docs user_edited_at

Revision ID: 0043
Revises: 0042
Create Date: 2026-05-15

Phase 2 of coach-driven enrichment extends the extractor + review UI to
achievements and positioning. Both surfaces need the same `user_edited_at`
cooldown signal that career_roles got in migration 0041 — distinct from
`updated_at`, which fires on any write including extractor-applied
proposals and would defeat the cooldown purpose.

Backfilled to `updated_at` on existing rows so legacy data doesn't all
read as "fresh" on day one (mirrors the 0041 pattern).

Forward-only. Downgrade reverses both columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "achievements",
        sa.Column("user_edited_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.add_column(
        "positioning_docs",
        sa.Column("user_edited_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.execute("UPDATE achievements SET user_edited_at = updated_at")
    op.execute("UPDATE positioning_docs SET user_edited_at = updated_at")


def downgrade() -> None:
    op.drop_column("positioning_docs", "user_edited_at")
    op.drop_column("achievements", "user_edited_at")
