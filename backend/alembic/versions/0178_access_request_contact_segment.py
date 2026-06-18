"""widen access_requests.segment CHECK to allow 'contact'

Revision ID: 0178
Revises: 0177
Create Date: 2026-06-18

The public contact form (footer + Privacy/Terms now point at /contact instead
of an unmonitored mailbox) reuses the access_requests lead-capture path, tagging
its submissions with segment='contact'. 0176 pinned the CHECK to the two segment
pages ('coach'/'company') and its docstring said to widen — not drop — it when a
third segment lands. This does exactly that.

Schema-only; no _KIND, so the prompt chain-drift guard does not apply.

Forward-only in production. downgrade() restores the two-value constraint and,
because re-adding it would fail while 'contact' rows exist, first deletes those
rows — destructive on downgrade, acceptable for local-dev reversal only.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0178"
down_revision: str | None = "0177"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONSTRAINT = "ck_access_requests_segment"
_TABLE = "access_requests"


def upgrade() -> None:
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(
        _CONSTRAINT,
        _TABLE,
        "segment IN ('coach', 'company', 'contact')",
    )


def downgrade() -> None:
    # Re-adding the narrower constraint fails if any 'contact' rows remain, so
    # drop them first. Forward-only in prod; this path is for local dev.
    op.execute("DELETE FROM access_requests WHERE segment = 'contact'")
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(
        _CONSTRAINT,
        _TABLE,
        "segment IN ('coach', 'company')",
    )
