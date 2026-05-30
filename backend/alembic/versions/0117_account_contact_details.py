"""accounts contact details — phone / location / linkedin_url / website

Revision ID: 0117
Revises: 0116
Create Date: 2026-05-30

Adds four nullable contact columns to ``accounts`` so a user can supply the
fields a CV contact header needs (and edit them in Settings) without having to
import a CV. Until now the account held only ``email`` (login identity), ``name``
and language prefs; phone/location/links had no home and only appeared on a
generated CV if typed into free-text CV markdown.

All nullable, no backfill: existing rows read NULL ("not provided"), which the
contact-header rendering treats as absent. Downgrade drops the columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0117"
down_revision: str | None = "0116"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("phone", sa.String(length=40), nullable=True))
    op.add_column("accounts", sa.Column("location", sa.String(length=200), nullable=True))
    op.add_column("accounts", sa.Column("linkedin_url", sa.String(length=300), nullable=True))
    op.add_column("accounts", sa.Column("website", sa.String(length=300), nullable=True))


def downgrade() -> None:
    op.drop_column("accounts", "website")
    op.drop_column("accounts", "linkedin_url")
    op.drop_column("accounts", "location")
    op.drop_column("accounts", "phone")
