"""drop career_roles.achievements JSONB (Phase 1.7 Phase E slice 5)

Revision ID: 0037
Revises: 0036
Create Date: 2026-05-14

Phase A built `career_roles.achievements` (a JSONB column carrying
inline {text, metric} dicts) as a stop-gap before Phase C introduced
the structured Achievement table. Phase C and Phase E's slice 1 plan
deferred this drop to the same commit that rewires RoleEditModal —
that's slice 5, this migration.

Defensive: query for any role with non-empty achievements before
dropping. If somehow a row exists (the founder ran the Phase A
extract that the test profile cleanup left in place), log a warning
and skip the drop so the migration is recoverable.

Forward-only. Downgrade recreates the column with the prior default;
the JSONB data lost on the upgrade drop is not recoverable, which is
acceptable here because today the column is empty everywhere (no
migration ever populated it; the user-facing path was through the
RoleEditModal which has now been removed).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    populated_count = bind.execute(
        sa.text("SELECT count(*) FROM career_roles WHERE achievements != '[]'::jsonb")
    ).scalar() or 0
    if populated_count == 0:
        op.drop_column("career_roles", "achievements")
    else:
        import logging
        logging.getLogger("alembic").warning(
            "career_roles.achievements has %d non-empty rows — skipping drop. "
            "Backfill into the achievements table manually before re-running.",
            populated_count,
        )


def downgrade() -> None:
    op.add_column(
        "career_roles",
        sa.Column(
            "achievements",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default="[]",
        ),
    )
