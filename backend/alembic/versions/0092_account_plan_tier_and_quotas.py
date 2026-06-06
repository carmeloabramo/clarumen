"""add accounts.plan_tier + quota counter columns - Phase 2.0 pricing tier foundation

Revision ID: 0092
Revises: 0091
Create Date: 2026-05-24

Adds the 3-tier pricing structure (Free / Pro Monthly / Pro Annual) at the
schema layer, plus quota counter columns for the Phase 2.2 enforcement ship.
Canonical reference: docs/14-pricing.md.

Six additive columns on `accounts`:

- plan_tier (String(16), NOT NULL, default 'free') — enum-like via CHECK
  constraint. Values: 'free' | 'pro_monthly' | 'pro_annual'.
- monthly_jobs_added (Integer, NOT NULL, default 0)
- monthly_apps_used (Integer, NOT NULL, default 0)
- monthly_coach_sessions (Integer, NOT NULL, default 0)
- monthly_quota_reset_at (TIMESTAMPTZ, NULL) — NULL means "never reset";
  Phase 2.2 enforcement sets it to now() + interval '1 month' on first quota
  use and rolls forward lazily on read.
- cv_uploads_lifetime (Integer, NOT NULL, default 0) — lifetime counter, not
  monthly.

Backfill on upgrade:
  subscription_status='active'   -> plan_tier='pro_monthly'
  subscription_status='inactive' -> plan_tier='free'

Preserves current beta semantics: today's active accounts keep paid-equivalent
access; new signups default to 'free' (the server_default).

`subscription_status` is intentionally left in place. Phase 2.1 (Stripe) will
deprecate it; this migration is foundation-only and behaviour-equivalent.

No endpoint changes. `require_plan` factory in deps.py and `quotas.py` service
ship alongside this migration but are not wired to any route.

Downgrade drops the six columns and the CHECK constraint cleanly.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0092"
down_revision: str | None = "0091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "plan_tier",
            sa.String(16),
            nullable=False,
            server_default="free",
        ),
    )
    op.add_column(
        "accounts",
        sa.Column(
            "monthly_jobs_added",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "accounts",
        sa.Column(
            "monthly_apps_used",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "accounts",
        sa.Column(
            "monthly_coach_sessions",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "accounts",
        sa.Column(
            "monthly_quota_reset_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "accounts",
        sa.Column(
            "cv_uploads_lifetime",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "ck_accounts_plan_tier",
        "accounts",
        "plan_tier IN ('free', 'pro_monthly', 'pro_annual')",
    )
    # Backfill from subscription_status. New columns are NOT NULL with
    # server_default='free', so this only matters for existing rows.
    op.execute(
        "UPDATE accounts SET plan_tier = 'pro_monthly' "
        "WHERE subscription_status = 'active'"
    )


def downgrade() -> None:
    op.drop_constraint("ck_accounts_plan_tier", "accounts", type_="check")
    op.drop_column("accounts", "cv_uploads_lifetime")
    op.drop_column("accounts", "monthly_quota_reset_at")
    op.drop_column("accounts", "monthly_coach_sessions")
    op.drop_column("accounts", "monthly_apps_used")
    op.drop_column("accounts", "monthly_jobs_added")
    op.drop_column("accounts", "plan_tier")
