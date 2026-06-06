"""job document paths — cover letter PDF/DOCX + tailored CV DOCX

Revision ID: 0042
Revises: 0041
Create Date: 2026-05-15

Adds three nullable Text columns to ``jobs`` so the backend can persist
paths to generated cover-letter PDFs/DOCX and tailored-CV DOCX files
(the existing ``tailored_cv_pdf_path`` covers CV PDF). Backing the
PDF + DOCX download buttons on the job detail page; both formats are
real user value (PDF for sending, DOCX for per-application tweaks).

Forward-only. Downgrade drops the three columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("tailored_cv_docx_path", sa.Text(), nullable=True))
    op.add_column("jobs", sa.Column("cover_letter_pdf_path", sa.Text(), nullable=True))
    op.add_column("jobs", sa.Column("cover_letter_docx_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "cover_letter_docx_path")
    op.drop_column("jobs", "cover_letter_pdf_path")
    op.drop_column("jobs", "tailored_cv_docx_path")
