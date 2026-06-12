"""jobs.cv_template_used — persist the CV's PDF template per job

Revision ID: 0166
Revises: 0165
Create Date: 2026-06-12

Which CSS template the tailored CV was last rendered with
("classic_executive" | "modern_minimalist" | "executive_bold"). Written by
tailor / render / condense; read by the cover-letter renderer so the
letter's typography follows the CV instead of a hardcoded
modern_minimalist. NULL = CV never rendered (cover letter falls back to
modern_minimalist).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0166'
down_revision: str | None = '0165'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("cv_template_used", sa.String(40), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobs", "cv_template_used")
