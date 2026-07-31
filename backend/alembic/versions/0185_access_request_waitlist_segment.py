"""widen access_requests.segment CHECK to allow 'waitlist' + make name nullable

Revision ID: 0185
Revises: 0184
Create Date: 2026-07-31

The public homepage (Landing.tsx) is swapping its primary CTA from a direct
`/signup` link (which 403s for anyone without an invite code while
`invites_required` is on) to an email-only "join the waitlist" form. Reuses
the access_requests lead-capture path from 0176/0178, tagging submissions
with segment='waitlist'. Unlike the coach/company/contact segments, the
waitlist form is deliberately email-only (lowest friction for a homepage
hero/nav CTA) — `name` is dropped to nullable so a waitlist row can persist
without one; the API layer (backend/app/api/leads.py) still requires `name`
for the three existing segments via a model validator.

Schema-only; no _KIND, so the prompt chain-drift guard does not apply.

Forward-only in production. downgrade() deletes 'waitlist' rows (mirrors
0178's destructive-downgrade precedent for this table), backfills any NULL
`name` to '' so the NOT NULL can be restored, then recreates the 3-value
constraint. Local-dev reversal only.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0185"
down_revision: str | None = "0184"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONSTRAINT = "ck_access_requests_segment"
_TABLE = "access_requests"


def upgrade() -> None:
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(
        _CONSTRAINT,
        _TABLE,
        "segment IN ('coach', 'company', 'contact', 'waitlist')",
    )
    op.alter_column(_TABLE, "name", nullable=True)


def downgrade() -> None:
    # Re-adding the narrower constraint fails if any 'waitlist' rows remain,
    # so drop them first. Forward-only in prod; this path is for local dev.
    op.execute("DELETE FROM access_requests WHERE segment = 'waitlist'")
    op.execute("UPDATE access_requests SET name = '' WHERE name IS NULL")
    op.alter_column(_TABLE, "name", nullable=False)
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(
        _CONSTRAINT,
        _TABLE,
        "segment IN ('coach', 'company', 'contact')",
    )
