"""education.grade — GPA / final graduation score

Revision ID: 0123
Revises: 0122
Create Date: 2026-05-30

Adds a nullable ``grade VARCHAR(60)`` to ``education`` for an optional GPA / final
score (e.g. "3.9/4.0", "110/110 cum laude", "First Class Honours"). Rendered inline
on the CV education line when present. No backfill. Downgrade drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0123"
down_revision: str | None = "0122"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("education", sa.Column("grade", sa.String(length=60), nullable=True))


def downgrade() -> None:
    op.drop_column("education", "grade")
