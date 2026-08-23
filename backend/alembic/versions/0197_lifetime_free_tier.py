"""Free allowances become lifetime; add a coach-turn ceiling and a quarterly tier

Revision ID: 0197
Revises: 0196
Create Date: 2026-08-23

Three changes, all from the tier recommendation in docs/21-market-and-tiers.md.

**1. The counters stop being monthly.** A free user who never converts cost
$2.93-4.47 *every month, indefinitely* — that is not customer acquisition cost,
it is cost of goods on a non-customer, and it compounds with every signup. The
same allowance granted once costs ~$2.10-3.10 total. At 100 free users that is
~$350/month recurring against ~$260 ever.

The columns are renamed rather than left alone, because a `monthly_` prefix on a
counter that is never reset is a lie the next reader would have to discover. The
rename is contained: four columns, two dicts in `services/quotas.py`, the model.

`monthly_quota_reset_at` is KEPT and becomes vestigial. It is the only record of
when a window last rolled, so dropping it would make a revert lossy; nothing
reads it after this migration. Remove it in a later pass if the model settles.

**2. `lifetime_coach_turns` — the last unbounded exposure.** The existing quota
sits on *synthesis*, not on messages, so a free account could hold unlimited
coach conversation behind nothing but the 30/hr burst cap: $2.16-3.46 per hour
sustained, ~$52-83/day theoretical. Every other free action was metered; this one
was simply never counted.

**3. `pro_quarterly` joins the plan_tier CHECK.** Job search is episodic — Teal
dropped annual entirely for 7/30/90-day windows and Resume.io bills 4-weekly.
EUR 228/year with no refund asks a year from someone who needs three months.

`pro_annual` stays in the CHECK deliberately. Retiring a plan means not selling
it; removing the value would break any row still holding it, and forward-only
migrations should not bet on a SELECT run at authoring time.

Existing counter values carry over untouched. They were monthly counts and become
lifetime counts, which slightly over-counts anyone with prior usage — accepted:
three accounts exist, two of them billing-exempt and therefore unmetered, so the
practical effect is nil and a reset would be a bigger lie than the carry-over.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0197"
down_revision: str = "0196"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RENAMES = [
    ("monthly_jobs_added", "lifetime_jobs_added"),
    ("monthly_apps_used", "lifetime_apps_used"),
    ("monthly_coach_sessions", "lifetime_coach_sessions"),
    ("monthly_cv_uploads", "lifetime_cv_uploads"),
]


def upgrade() -> None:
    for old, new in _RENAMES:
        op.alter_column("accounts", old, new_column_name=new)

    op.add_column(
        "accounts",
        sa.Column(
            "lifetime_coach_turns",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )

    op.drop_constraint("ck_accounts_plan_tier", "accounts", type_="check")
    op.create_check_constraint(
        "ck_accounts_plan_tier",
        "accounts",
        "plan_tier IN ('free', 'pro_monthly', 'pro_quarterly', 'pro_annual')",
    )


def downgrade() -> None:
    # Any pro_quarterly row must land somewhere the old CHECK accepts, or the
    # constraint below fails on data this migration itself made legal.
    op.execute("UPDATE accounts SET plan_tier = 'pro_monthly' WHERE plan_tier = 'pro_quarterly'")
    op.drop_constraint("ck_accounts_plan_tier", "accounts", type_="check")
    op.create_check_constraint(
        "ck_accounts_plan_tier",
        "accounts",
        "plan_tier IN ('free', 'pro_monthly', 'pro_annual')",
    )

    op.drop_column("accounts", "lifetime_coach_turns")
    for old, new in _RENAMES:
        op.alter_column("accounts", new, new_column_name=old)
