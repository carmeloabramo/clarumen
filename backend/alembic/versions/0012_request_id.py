"""llm_usage: add request_id for log correlation

Revision ID: 0012
Revises: 0011
Create Date: 2026-05-10

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "llm_usage",
        sa.Column("request_id", sa.String(40), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("llm_usage", "request_id")
