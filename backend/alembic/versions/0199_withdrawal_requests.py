"""Withdrawal function — subscription start date, and a durable record of withdrawals

Revision ID: 0199
Revises: 0198
Create Date: 2026-08-26

Art. 6:230oa BW (in force 2026-07-16) requires a clearly visible, always-available
function on the online interface through which a consumer can submit a withdrawal
from a distance contract, and requires the trader to confirm receipt "onverwijld
op een duurzame gegevensdrager, onder vermelding van informatie over de inhoud
van de verklaring en de datum en het tijdstip van indiening".

Two columns' worth of problem, both of which the existing schema cannot answer.

**`accounts.subscription_started_at`** — the withdrawal period runs 14 days from
`de dag waarop de overeenkomst wordt gesloten` (art. 6:230o(1)(a)), so the UI
cannot decide whether to show the function without knowing when the contract was
concluded. Nothing recorded that: `plan_tier` says what they have, never when it
started. Deriving it from `auth_events` was rejected — the retention sweep nulls
`account_id` at 90 days, so an audit log is the wrong place to hang entitlement
logic even where the 14-day window makes the staleness harmless in practice.
Deriving it from Stripe was rejected too: rendering a settings page should not
depend on a third-party round trip.

**`withdrawal_requests`** — the declaration itself. This is evidence, and the
tables that might otherwise have held it are both wrong for the purpose:
`auth_events` is anonymised at 90 days and `events` likewise, whereas a
withdrawal can be disputed long afterwards. `submitted_at` is stored explicitly
rather than relying on `created_at` because art. 6:230oa(4) requires the receipt
to state the time of submission, and the value we send the consumer must be the
value we keep.

`account_id` is ON DELETE SET NULL, not CASCADE: a withdrawal is a record of a
contractual act between two parties, and it must survive the consumer later
erasing their account — `account_email` is retained for the same reason. That is
a deliberate residual identifier, matching the `api_write_flags.account_ref`
precedent, and it belongs in the ROPA and the DSAR procedure rather than being
quietly assumed.
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision = "0199"
down_revision = "0198"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("subscription_started_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "withdrawal_requests",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        # Retained through erasure on purpose — see the module docstring.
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
    # The founder's working query is "what has come in that I have not refunded",
    # which is a scan over an unindexed nullable column without this.
    op.create_index(
        "ix_withdrawal_requests_submitted",
        "withdrawal_requests",
        ["submitted_at"],
    )
    op.create_index(
        "ix_withdrawal_requests_account",
        "withdrawal_requests",
        ["account_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_withdrawal_requests_account", table_name="withdrawal_requests")
    op.drop_index("ix_withdrawal_requests_submitted", table_name="withdrawal_requests")
    op.drop_table("withdrawal_requests")
    op.drop_column("accounts", "subscription_started_at")
