"""master_cvs.composed_at — staleness tracking for the CVs tab

Revision ID: 0050
Revises: 0049
Create Date: 2026-05-15

Adds a nullable timestamp set when cv_composer.compose_master_cv writes
back to content_md. Lets the GET /strategy/master-cvs endpoint compute a
derived is_stale flag per slot by comparing composed_at against the
MAX(updated_at) of the rows the slot actually depends on (career_roles
in role_ids, achievements in achievement_ids_by_role, the account's
positioning_doc).

NULL means "never composed" — the frontend treats that as not-stale-yet
(no banner) since there's nothing to compare against.

Forward-only. Downgrade drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "master_cvs",
        sa.Column("composed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("master_cvs", "composed_at")
