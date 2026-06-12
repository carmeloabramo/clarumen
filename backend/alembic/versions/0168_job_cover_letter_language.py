"""jobs.cover_letter_language — persist the letter's generation language

Revision ID: 0168
Revises: 0167
Create Date: 2026-06-12

Language the cover letter was generated in (target_language override or the
account's cv_language at generation time). Read by the PDF/DOCX renderer to
localize the deterministic sign-off ("Best regards," / "Cordiali saluti," /
…). NULL on legacy rows — renderer falls back to detected_language, then the
account's cv_language, then "en".
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0168'
down_revision: str | None = '0167'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("cover_letter_language", sa.String(5), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobs", "cover_letter_language")
