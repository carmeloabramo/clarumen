"""invite-only beta: signup cap, full-access invite codes, editable free limits, pay survey

Revision ID: 0209
Revises: 0208
Create Date: 2026-12-03

Invite-only free beta:

  * platform_config.signup_cap - the most accounts that may ever complete a
    first sign-in. 0 = no cap. Checked at /auth/request (refusal by email) and
    enforced at /auth/verify under an advisory lock, so a burst of new users
    cannot overshoot it. Counts verified, non-demo accounts. Independent of
    invites_required: a cap holds even with a valid code in hand.
  * invite_codes.grants_full_access - when TRUE, the account that redeems the
    code is marked billing_exempt at its first sign-in, so beta testers get
    every feature instead of the lifetime free-tier allowance. The daily LLM
    spend limits in platform_config still apply to them.

  * platform_config.free_limits - JSONB overrides for the free-tier
    allowances ({"jobs": 5, ...}); NULL or a missing key falls back to
    services/quotas.py _FREE_LIMITS. Edited in Admin -> Settings so limits
    can be loosened mid-beta without a deploy.
  * pay_survey_responses - the "would you pay to keep going?" answer a free
    user gives when they hit an allowance during the beta. One row per
    answer; account FK cascades on erasure.

All default to the old behaviour (no cap, plain free tier). Forward-only in
production; downgrade drops both columns for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0209"
down_revision: str | None = "0208"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "platform_config",
        sa.Column("signup_cap", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_platform_config_signup_cap", "platform_config", "signup_cap >= 0"
    )
    op.add_column(
        "invite_codes",
        sa.Column(
            "grants_full_access", sa.Boolean, nullable=False, server_default=sa.false()
        ),
    )


    op.add_column(
        "platform_config",
        sa.Column("free_limits", postgresql.JSONB, nullable=True),
    )
    op.create_table(
        "pay_survey_responses",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("trigger_kind", sa.String(32), nullable=True),
        sa.Column("answer", sa.String(8), nullable=False),
        sa.Column("price_eur_month", sa.Integer, nullable=True),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "answer IN ('yes', 'maybe', 'no')", name="ck_pay_survey_answer"
        ),
        sa.CheckConstraint(
            "price_eur_month IS NULL OR (price_eur_month >= 0 AND price_eur_month <= 1000)",
            name="ck_pay_survey_price",
        ),
    )
    op.create_index(
        "ix_pay_survey_responses_account_id", "pay_survey_responses", ["account_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_pay_survey_responses_account_id", table_name="pay_survey_responses")
    op.drop_table("pay_survey_responses")
    op.drop_column("platform_config", "free_limits")
    op.drop_column("invite_codes", "grants_full_access")
    op.drop_constraint("ck_platform_config_signup_cap", "platform_config", type_="check")
    op.drop_column("platform_config", "signup_cap")
