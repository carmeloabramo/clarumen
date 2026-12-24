"""drop withdrawal_requests (the art. 6:230oa withdrawal function)

Revision ID: 0298
Revises: 0297
Create Date: 2026-12-23

The withdrawal function existed because the hosted service sold subscriptions
to Dutch consumers. Clarumen is now self-hosted with billing switched off, so
there is no contract to withdraw from and the function, its receipt email and
this table go. `accounts.subscription_started_at` stays: billing still sets it.

The table held no rows outside the hosted database (payments never went live).
Forward-only in production; downgrade recreates the empty table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0298"
down_revision: str | None = "0297"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_withdrawal_requests_account", table_name="withdrawal_requests")
    op.drop_index("ix_withdrawal_requests_submitted", table_name="withdrawal_requests")
    op.drop_table("withdrawal_requests")


def downgrade() -> None:
    op.create_table(
        "withdrawal_requests",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("account_email", sa.String(255), nullable=False),
        sa.Column("consumer_name", sa.String(200), nullable=False),
        sa.Column("plan_tier", sa.String(16), nullable=False),
        sa.Column("contract_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirm_email", sa.String(255), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("receipt_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stripe_subscription_id", sa.String(64), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_withdrawal_requests_submitted", "withdrawal_requests", ["submitted_at"]
    )
    op.create_index("ix_withdrawal_requests_account", "withdrawal_requests", ["account_id"])
