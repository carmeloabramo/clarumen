"""accounts.password_hash and accounts.google_sub for self-hosted sign-in

Revision ID: 0297
Revises: 0296
Create Date: 2026-12-16

Self-hosting (docs/32-self-hosting.md): password and Google sign-in, so an
install on a home server needs no paid email service. Both columns are NULL
for every existing account; nothing changes for magic-link sign-in.

Forward-only in production; downgrade drops the columns.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0297"
down_revision: str | None = "0296"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("password_hash", sa.String(length=255), nullable=True))
    op.add_column("accounts", sa.Column("google_sub", sa.String(length=255), nullable=True))
    op.create_unique_constraint("accounts_google_sub_key", "accounts", ["google_sub"])


def downgrade() -> None:
    op.drop_constraint("accounts_google_sub_key", "accounts", type_="unique")
    op.drop_column("accounts", "google_sub")
    op.drop_column("accounts", "password_hash")
