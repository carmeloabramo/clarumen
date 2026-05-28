"""jobs.tailored_cv_pages — page count of last rendered tailored CV

Revision ID: 0107
Revises: 0106
Create Date: 2026-05-28

Adds a nullable ``tailored_cv_pages INTEGER`` to ``jobs``. Set at PDF
render time from the template-laid-out WeasyPrint document
(``len(HTML(...).render().pages)``) so the frontend can warn when the
job-targeted CV exceeds 2 pages and offer the condense action.

NULL means "not rendered yet, or invalidated" — the column is reset to
NULL wherever the rendered PDF path is reset (manual markdown edit,
re-tailor, condense). No backfill: existing rows simply read NULL until
their next render.

Downgrade drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0107"
down_revision: str | None = "0106"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("tailored_cv_pages", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobs", "tailored_cv_pages")
