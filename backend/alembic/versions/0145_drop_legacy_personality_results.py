"""drop legacy schwartz/wlcs personality results (battery v2 cleanup)

Revision ID: 0145
Revises: 0144
Create Date: 2026-06-06

Single-user simplification of the battery v2 migration UX: the product
has one user, so the keep-legacy-rows-with-badges path shipped earlier
today is unnecessary complexity. The retired kinds' stored rows are
deleted outright; the frontend legacy cards, the 410 POST branch, and
the _strategy_context legacy render fallbacks are removed in the same
commit. The licensed instruments themselves left the repo in Phase 1
(commit 388cf3e) - this only removes the stored scores.

Destructive and intentionally so (cf. 0033): downgrade cannot restore
deleted scores and is a documented no-op.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0145"
down_revision: str | None = "0144"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "DELETE FROM personality_results WHERE test_kind IN ('schwartz', 'wlcs')"
        )
    )


def downgrade() -> None:
    # Deleted scores are unrecoverable; the retired instruments may not be
    # re-administered for licensing reasons anyway. Fail loudly rather
    # than silently succeed (2026-06-06 review: the pattern 0033 should
    # have modelled).
    raise NotImplementedError(
        "0145 deleted legacy schwartz/wlcs personality_results rows; "
        "the data is unrecoverable and downgrade cannot restore it."
    )
