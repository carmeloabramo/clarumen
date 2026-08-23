"""Stripe billing — customer/subscription ids on accounts, webhook idempotency ledger

Revision ID: 0198
Revises: 0197
Create Date: 2026-08-23

`plan_tier` has been admin-set since 0092. This is the schema half of handing it
to Stripe.

**`accounts.stripe_customer_id`** — the join between an account and Stripe.
Nullable because most accounts never reach checkout, and unique because two
accounts sharing a customer would make every webhook ambiguous about which
entitlement to write. Indexed because the webhook's only lookup is by this
column: Stripe events carry the customer id, never our account id.

**`accounts.stripe_subscription_id`** — the active subscription, so a tier change
can update it without a round-trip to list a customer's subscriptions. Also
nullable and unique.

Neither column is the source of truth for entitlement. `plan_tier` remains that,
and `billing_exempt` still overrides it — a comp account has no Stripe customer
at all, which is precisely why comp access could not be a `plan_tier` value.

**`stripe_events`** — webhook idempotency. Stripe retries until it gets a 2xx, so
a non-idempotent handler double-applies. The event id is the primary key and the
insert is `ON CONFLICT DO NOTHING`; a no-op insert means "already handled".

The insert shares a transaction with the handling it guards. That ordering is
load-bearing: mark-then-handle in separate transactions loses an event whenever
handling fails, because the marker survives, Stripe retries, and we skip it as a
duplicate. Rolling both back together means the retry finds no row and does the
work properly. Hence no `error` column — a failed event must leave nothing here.

`received_at` is indexed for the daily reaper in `cron.run_maintenance`; Stripe
abandons retries long before the retention window, so old rows are unreachable.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0198"
down_revision: str = "0197"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("stripe_customer_id", sa.String(64), nullable=True))
    op.add_column("accounts", sa.Column("stripe_subscription_id", sa.String(64), nullable=True))
    op.create_index(
        "ix_accounts_stripe_customer_id",
        "accounts",
        ["stripe_customer_id"],
        unique=True,
    )
    op.create_index(
        "ix_accounts_stripe_subscription_id",
        "accounts",
        ["stripe_subscription_id"],
        unique=True,
    )

    op.create_table(
        "stripe_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_stripe_events_received_at", "stripe_events", ["received_at"])


def downgrade() -> None:
    op.drop_index("ix_stripe_events_received_at", table_name="stripe_events")
    op.drop_table("stripe_events")
    op.drop_index("ix_accounts_stripe_subscription_id", table_name="accounts")
    op.drop_index("ix_accounts_stripe_customer_id", table_name="accounts")
    op.drop_column("accounts", "stripe_subscription_id")
    op.drop_column("accounts", "stripe_customer_id")
