"""free-tier daily LLM cap + monthly spend alert threshold

Revision ID: 0282
Revises: 0281
Create Date: 2026-12-07

Step 1 of docs/31-unit-economics.md.

- `platform_config.free_account_daily_budget_cents` (int, NULL): the daily cap
  for free accounts. NULL = same as `account_daily_budget_cents`, which is
  today's behaviour, so nothing changes on deploy. `account_daily_budget_cents`
  keeps applying to every other account (paid, comp).
- `platform_config.global_monthly_budget_cents` (int, default 0): a monthly
  spend line for the Health page and the nightly digest. Shown and alerted
  on, NOT enforced; the global daily cap stays the circuit breaker. 0 = none.

Forward-only in production; downgrade drops both columns.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0282"
down_revision: str | None = "0281"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "platform_config",
        sa.Column("free_account_daily_budget_cents", sa.Integer(), nullable=True),
    )
    op.add_column(
        "platform_config",
        sa.Column(
            "global_monthly_budget_cents", sa.Integer(), nullable=False, server_default="0"
        ),
    )


def downgrade() -> None:
    op.drop_column("platform_config", "global_monthly_budget_cents")
    op.drop_column("platform_config", "free_account_daily_budget_cents")
