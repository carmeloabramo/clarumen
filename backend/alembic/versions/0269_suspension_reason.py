"""accounts.suspension_reason — who suspended the account

Revision ID: 0269
Revises: 0268
Create Date: 2026-12-05

Bug hunt Dec 5 2026, owner decision: a Stripe payment may lift only a
payment-caused suspension. Before this, any entitled
`customer.subscription.updated` (which also fires on a card change) set
`subscription_status='active'`, undoing an admin abuse suspension.

Values: 'payment' (dunning) | 'admin' (set from /admin/accounts) | NULL
(account is active). Backfill: payments have never been live, so an account
that is inactive today with no Stripe subscription was suspended by an admin.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0269"
down_revision: str | None = "0268"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("suspension_reason", sa.String(16), nullable=True))
    op.create_check_constraint(
        "ck_accounts_suspension_reason",
        "accounts",
        "suspension_reason IS NULL OR suspension_reason IN ('payment', 'admin')",
    )
    op.execute(
        """
        UPDATE accounts
        SET suspension_reason = CASE
            WHEN stripe_subscription_id IS NULL THEN 'admin' ELSE 'payment' END
        WHERE subscription_status <> 'active'
        """
    )


def downgrade() -> None:
    op.drop_constraint("ck_accounts_suspension_reason", "accounts", type_="check")
    op.drop_column("accounts", "suspension_reason")
