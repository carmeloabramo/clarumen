"""education + credentials tables

Revision ID: 0118
Revises: 0117
Create Date: 2026-05-30

Two structured background tables complementing career_roles (work history):

- ``education``: institution, degree, field_of_study, start/end dates, location,
  notes. All but institution nullable.
- ``credentials``: unified certifications + courses via a ``kind`` discriminator
  (CHECK in 'certification','course'); name + nullable issuer/issue_date/
  expiry_date/credential_id/url. ``issuer`` doubles as course provider,
  ``issue_date`` as completion date.

Both account-scoped (FK CASCADE) with an account_id index. They feed the CV
pipeline via _strategy_context. Downgrade drops both tables.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0118"
down_revision: str | None = "0117"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "education",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("institution", sa.String(length=200), nullable=False),
        sa.Column("degree", sa.String(length=200), nullable=True),
        sa.Column("field_of_study", sa.String(length=200), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("location", sa.String(length=200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_education_account_id", "education", ["account_id"])

    op.create_table(
        "credentials",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("issuer", sa.String(length=200), nullable=True),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("credential_id", sa.String(length=200), nullable=True),
        sa.Column("url", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('certification', 'course')", name="ck_credential_kind"),
    )
    op.create_index("ix_credentials_account_id", "credentials", ["account_id"])


def downgrade() -> None:
    op.drop_index("ix_credentials_account_id", table_name="credentials")
    op.drop_table("credentials")
    op.drop_index("ix_education_account_id", table_name="education")
    op.drop_table("education")
