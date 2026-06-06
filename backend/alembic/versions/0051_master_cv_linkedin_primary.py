"""master_cvs.is_linkedin_primary — LinkedIn primary-direction picker

Revision ID: 0051
Revises: 0050
Create Date: 2026-05-16

Adds a NOT NULL boolean per master_cvs row plus a partial unique
index enforcing "at most one row per account with is_linkedin_primary
= TRUE" at the database layer. The LinkedIn generator agent reads the
primary slot's content_md as a distinguished framing block when one
is set; falls back to the existing all-slots context dump otherwise.

Closes audit Tier 3 #2 (last item) from the May 16 four-lens audit.
No backfill — every existing row starts FALSE, the LinkedInTab nudges
the user to pick one. Avoids silently changing LinkedIn generation
output for existing users post-deploy.

Forward-only. Downgrade drops the index then the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "master_cvs",
        sa.Column(
            "is_linkedin_primary",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    # Postgres partial unique index — race-safe at the DB layer; only
    # rows WHERE is_linkedin_primary = TRUE are constrained. FALSE rows
    # repeat freely (each account starts with all three slots FALSE).
    op.create_index(
        "uq_master_cv_linkedin_primary_per_account",
        "master_cvs",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text("is_linkedin_primary = TRUE"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_master_cv_linkedin_primary_per_account", table_name="master_cvs"
    )
    op.drop_column("master_cvs", "is_linkedin_primary")
