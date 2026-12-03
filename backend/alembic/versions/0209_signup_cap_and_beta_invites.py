"""signup cap on platform_config + invite codes that grant full access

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

Both default to the old behaviour (no cap, plain free tier). Forward-only in
production; downgrade drops both columns for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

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


def downgrade() -> None:
    op.drop_column("invite_codes", "grants_full_access")
    op.drop_constraint("ck_platform_config_signup_cap", "platform_config", type_="check")
    op.drop_column("platform_config", "signup_cap")
