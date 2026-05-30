"""accounts first_name + last_name (split of name)

Revision ID: 0122
Revises: 0121
Create Date: 2026-05-30

Splits the single ``accounts.name`` into structured ``first_name`` + ``last_name``
(the new source of truth) while keeping ``name`` as a derived, synced full name so
every reader (CV header, download filename, greeting, nav, admin, export) is
unchanged. Backfills the parts from the existing ``name``: first whitespace token
-> first_name, the remainder -> last_name (no space -> first_name only). Both
nullable. Downgrade drops the columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0122"
down_revision: str | None = "0121"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("first_name", sa.String(length=60), nullable=True))
    op.add_column("accounts", sa.Column("last_name", sa.String(length=60), nullable=True))
    # Backfill from the existing full name. trim first; first token is the given
    # name, the rest is the surname (NULL when there is no second token).
    op.execute(
        """
        UPDATE accounts
        SET first_name = NULLIF(split_part(btrim(name), ' ', 1), ''),
            last_name = NULLIF(
                btrim(substr(btrim(name), length(split_part(btrim(name), ' ', 1)) + 1)),
                ''
            )
        WHERE btrim(coalesce(name, '')) <> ''
        """
    )


def downgrade() -> None:
    op.drop_column("accounts", "last_name")
    op.drop_column("accounts", "first_name")
