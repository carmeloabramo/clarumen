"""accounts, magic_tokens tables; profiles.account_id FK

Revision ID: 0014
Revises: 0013
Create Date: 2026-05-10

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    op.create_table(
        "magic_tokens",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("account_id", PG_UUID(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("used_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_magic_tokens_token_hash", "magic_tokens", ["token_hash"])

    op.add_column("profiles", sa.Column("account_id", PG_UUID(as_uuid=True), nullable=True))

    # Backfill: create a placeholder account per existing profile
    op.execute("""
        INSERT INTO accounts (id, email)
        SELECT gen_random_uuid(), lower(regexp_replace(name, '[^a-zA-Z0-9]', '', 'g')) || '@placeholder.local'
        FROM profiles
        WHERE account_id IS NULL
    """)
    op.execute("""
        UPDATE profiles p
        SET account_id = a.id
        FROM accounts a
        WHERE p.account_id IS NULL
          AND a.email = lower(regexp_replace(p.name, '[^a-zA-Z0-9]', '', 'g')) || '@placeholder.local'
    """)

    op.create_foreign_key(
        "fk_profiles_account_id", "profiles", "accounts",
        ["account_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_profiles_account_id", "profiles", ["account_id"])


def downgrade() -> None:
    op.drop_index("ix_profiles_account_id", table_name="profiles")
    op.drop_constraint("fk_profiles_account_id", "profiles", type_="foreignkey")
    op.drop_column("profiles", "account_id")
    op.drop_index("ix_magic_tokens_token_hash", table_name="magic_tokens")
    op.drop_table("magic_tokens")
    op.drop_table("accounts")
