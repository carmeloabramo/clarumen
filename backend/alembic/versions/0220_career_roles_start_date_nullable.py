"""career_roles.start_date nullable - undated imported roles

Revision ID: 0220
Revises: 0219
Create Date: 2026-12-05

Phase 1 PR 7 of the Dec 2026 prompt fix plan (review finding #7, owner
decision 5 on 2026-12-05): when a pasted CV gives no date for a role, the
import keeps the role with start_date NULL and the Career Base asks the user
for it, instead of the extractor inventing January 1 or the role being
dropped by validation.

Additive and instant on Postgres (DROP NOT NULL takes a brief ACCESS
EXCLUSIVE lock and does not rewrite the table). Existing rows are unchanged.

downgrade() backfills any NULL start_date with the row's created_at date so
NOT NULL can be restored; that value is a placeholder, not a real start date.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0220"
down_revision: str | None = "0219"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Catalog-only change, but it needs ACCESS EXCLUSIVE: fail fast rather than
    # queue every career_roles read behind a long transaction during deploy.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.alter_column("career_roles", "start_date", existing_type=sa.Date(), nullable=True)


def downgrade() -> None:
    op.execute(
        "UPDATE career_roles SET start_date = created_at::date WHERE start_date IS NULL"
    )
    op.alter_column("career_roles", "start_date", existing_type=sa.Date(), nullable=False)
