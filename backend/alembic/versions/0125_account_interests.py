"""accounts.interests array

Revision ID: 0125
Revises: 0124
Create Date: 2026-05-30

Adds ``interests TEXT[] NOT NULL DEFAULT '{}'`` to ``accounts`` — optional
interests/hobbies/activities tags (coach context + optional CV section). Same
shape as linkedin top_skills. Downgrade drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from alembic import op

revision: str = "0125"
down_revision: str | None = "0124"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "interests",
            ARRAY(sa.String()),
            nullable=False,
            server_default="{}",
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "interests")
