"""add llm_model to profiles

Revision ID: 0006
Revises: 0005
Create Date: 2026-05-10

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "profiles",
        sa.Column("llm_model", sa.String(100), nullable=False, server_default="claude-opus-4-7"),
    )


def downgrade() -> None:
    op.drop_column("profiles", "llm_model")
