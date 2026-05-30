"""publications + patents tables

Revision ID: 0128
Revises: 0127
Create Date: 2026-05-30

STEM research output — manual entry, coach-first (CV rendering deferred). Both
account-scoped (FK CASCADE). Downgrade drops both.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0128"
down_revision: str | None = "0127"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "publications",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", PG_UUID(as_uuid=True),
                  sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("authors", sa.String(length=500), nullable=True),
        sa.Column("venue", sa.String(length=300), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("url", sa.String(length=300), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_publications_account_id", "publications", ["account_id"])

    op.create_table(
        "patents",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", PG_UUID(as_uuid=True),
                  sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("inventors", sa.String(length=500), nullable=True),
        sa.Column("patent_number", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("filing_date", sa.Date(), nullable=True),
        sa.Column("grant_date", sa.Date(), nullable=True),
        sa.Column("url", sa.String(length=300), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'granted')", name="ck_patent_status"),
    )
    op.create_index("ix_patents_account_id", "patents", ["account_id"])


def downgrade() -> None:
    op.drop_index("ix_patents_account_id", table_name="patents")
    op.drop_table("patents")
    op.drop_index("ix_publications_account_id", table_name="publications")
    op.drop_table("publications")
