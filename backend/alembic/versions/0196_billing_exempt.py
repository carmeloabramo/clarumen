"""billing_exempt — a third field, because plan_tier is about to belong to Stripe

Revision ID: 0196
Revises: 0195
Create Date: 2026-08-22

Comp access (full entitlements, never billed — the founder's own accounts, a
design partner, a support goodwill grant) has until now been faked by setting
`plan_tier = 'pro_monthly'`. That works only while nothing else writes the
column.

**It stops working the moment Stripe ships.** The billing plan makes the webhook
*"the only thing that may write plan_tier"*. A comp account has no Stripe
subscription, so the first reconciliation or `customer.subscription.deleted`
resets it to `free` — silently, and at renewal time rather than deploy time,
which is far harder to notice.

So comp access becomes a third orthogonal field, extending the two-fields-two-
questions pattern already documented in docs/14-pricing.md:

    subscription_status  ->  Is this account in good standing?   (admin)
    plan_tier            ->  What is it entitled to?             (Stripe, later)
    billing_exempt       ->  Is it exempt from billing entirely? (admin ONLY)

**The backfill correction.** Migration 0092 ran
`UPDATE accounts SET plan_tier='pro_monthly' WHERE subscription_status='active'`
— and `active` is every signup's default, so it silently made every account of
the day a paid tier that bypasses all four quotas. Verified 2026-08-22: of three
accounts, two are `pro_monthly` from exactly that backfill.

Those rows are corrected here, and the correction is provable rather than
assumed: **there is no payment integration** — no `stripe` dependency, no
`STRIPE_*` variable, no webhook route. Therefore no account can legitimately
hold a paid tier, and every current `pro_monthly` is a comp grant by definition.
Rewriting them as `free` + `billing_exempt = true` is a lossless statement of
what they always actually were.

Deliberately NOT a general rule: this is a one-time correction of a known bad
backfill under a condition (zero payment integration) that will never hold
again. Once Stripe writes plan_tier, a paid tier means a paying customer.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0196"
down_revision: str = "0195"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "billing_exempt",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    # Order matters: grant the exemption BEFORE demoting the tier, so there is
    # no instant — not even inside this transaction — where a real user has
    # neither a paid tier nor an exemption.
    op.execute(
        "UPDATE accounts SET billing_exempt = true "
        "WHERE plan_tier IN ('pro_monthly', 'pro_annual')"
    )
    op.execute(
        "UPDATE accounts SET plan_tier = 'free' "
        "WHERE plan_tier IN ('pro_monthly', 'pro_annual')"
    )


def downgrade() -> None:
    # Restore the pre-0196 shape: exempt accounts were represented as
    # pro_monthly, so put them back that way before dropping the column, or the
    # downgrade would strip their access entirely.
    op.execute("UPDATE accounts SET plan_tier = 'pro_monthly' WHERE billing_exempt = true")
    op.drop_column("accounts", "billing_exempt")
