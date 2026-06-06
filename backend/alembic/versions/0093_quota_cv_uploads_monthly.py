"""add accounts.monthly_cv_uploads + raise free-tier quotas (Bucket A item A21)

Revision ID: 0093
Revises: 0092
Create Date: 2026-05-27

Pre-UAT readiness ship (`docs/15-uat-readiness-assessment.md` Bucket A item A21).

Two behavioural quota changes, one schema change:

1. **Schema change** — adds `accounts.monthly_cv_uploads` (Integer, NOT NULL,
   default 0). New canonical counter for CV-upload parsing.
2. **Quota flip** — CV-upload quota becomes "1 per calendar month" (was "1 per
   account lifetime"). Read-side in `services/quotas.py` switches to the new
   column. Phase 2.2 lazy-reset will zero this counter alongside the other
   monthly counters.
3. **Quota raise** — job-add free limit goes from 5 → 10 per calendar month
   (pure config in `services/quotas.py`; no schema change, no migration data).

Why: the marketing audit flagged 5 jobs/month as too tight (active searchers
scan 20+/week and hit the wall in week 1 before the coach gets to convert).
The 1-lifetime CV upload is harsh on users who iterate after learning the
product wants structured input. See `docs/14-pricing.md` resolved section +
`docs/15-uat-readiness-assessment.md` Bucket A A21.

`cv_uploads_lifetime` (added in 0092) is **NOT dropped**. It remains as a
historical lifetime counter that the application now ignores for gating.
Dropping it would force a destructive migration; keeping it costs one INT
column per account row and preserves downgrade simplicity.

Downgrade drops `monthly_cv_uploads`. The quota constants in `quotas.py` are
code-level and revert with the application rollback, not with this migration.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0093"
down_revision: str | None = "0092"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "monthly_cv_uploads",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "monthly_cv_uploads")
