"""jobs.role_placements — per-role CV placement overrides

Revision ID: 0153
Revises: 0152
Create Date: 2026-06-07

Per-job map of explicit role placements for tailoring:
{"<career_role_id>": "main" | "other" | "exclude"} — an absent id means
Auto (the model decides via the cutoff + relevance tiering). Set from the
TailoringView panel; read by tailor + condense so re-runs honor the user's
choices. NULL = no overrides.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0153'
down_revision: str | None = '0152'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("role_placements", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobs", "role_placements")
