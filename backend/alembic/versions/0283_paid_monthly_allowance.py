"""paid monthly AI allowance; free daily cap set to $1

Revision ID: 0283
Revises: 0282
Create Date: 2026-12-07

Step 2 of docs/31-unit-economics.md.

- `platform_config.paid_monthly_allowance_cents` (int, default 0): the AI spend
  each paid or comp account may reach in one 30-day period, counted from
  `accounts.subscription_started_at` (or `created_at` when there is none).
  0 = off, so enforcement starts only when the owner sets an amount.
- Data: `free_account_daily_budget_cents` goes from NULL ("follow the account
  cap") to 100 ($1), as the owner decided on 2026-12-07. Only a NULL row is
  touched; an explicit value set in Admin is kept. This stops the free cap from
  following the paid daily cap once that is cleared in favour of the allowance.

Forward-only in production; downgrade drops the column and leaves the free cap
as it is (its old NULL meant the same as an explicit value only by accident).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0283"
down_revision: str | None = "0282"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "platform_config",
        sa.Column(
            "paid_monthly_allowance_cents", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.execute(
        "UPDATE platform_config SET free_account_daily_budget_cents = 100 "
        "WHERE free_account_daily_budget_cents IS NULL"
    )


def downgrade() -> None:
    op.drop_column("platform_config", "paid_monthly_allowance_cents")
