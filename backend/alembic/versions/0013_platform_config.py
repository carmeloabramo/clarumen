"""platform_config table for admin-editable settings

Revision ID: 0013
Revises: 0012
Create Date: 2026-05-10

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_config",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("global_daily_budget_cents", sa.Integer, nullable=False, server_default="0"),
        sa.Column("profile_daily_budget_cents", sa.Integer, nullable=False, server_default="0"),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    # Seed the single row with env-var defaults so existing deployments keep current behaviour.
    op.execute(
        "INSERT INTO platform_config (id, global_daily_budget_cents, profile_daily_budget_cents) "
        "VALUES (1, 0, 0) ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    op.drop_table("platform_config")
