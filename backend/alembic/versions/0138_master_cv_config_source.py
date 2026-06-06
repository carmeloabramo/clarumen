"""add master_cvs.config_source - provenance of the slot's recompose config

Revision ID: 0138
Revises: 0137
Create Date: 2026-06-05

UX follow-up to the 0137 save-to-library ship. After a coach save, the
Strategy Library shows the coach-written role selection with no provenance:
the user cannot tell (1) that the ticked roles came from the coach session,
nor (2) whether the all-roles state was a deliberate coach choice or the
server-side fallback in `_resolve_direction_role_ids` (which selects ALL
account roles when the synthesis emitted no usable `role_ids`). Validated
by a frontend UX review on 2026-06-05 after the product owner hit the
confusion live.

New nullable column `master_cvs.config_source`:
  - 'coach'          - save-to-library resolved the synthesis role_ids
  - 'coach_fallback' - save-to-library fell back to all account roles
  - NULL             - manual configuration (user owns the selection)

Written by POST /coach/sessions/{id}/save-to-library; cleared back to NULL
by PUT /strategy/master-cvs/{slot} whenever the body carries `role_ids` or
`achievement_ids_by_role` (the user took ownership of the config). The
frontend renders a "built by your coach" banner when non-NULL and an
"all roles by default" badge for 'coach_fallback'.

No backfill: pre-0138 rows read as NULL (manual), which is the correct
conservative default - the banner/badge simply do not show for them.

Forward-only in production; downgrade drops the column for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0138"
down_revision: str | None = "0137"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "master_cvs",
        sa.Column("config_source", sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("master_cvs", "config_source")
