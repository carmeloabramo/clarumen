"""mcp_tokens: personal access tokens for the MCP server

Revision ID: 0289
Revises: 0288
Create Date: 2026-12-11

Phase 0, PR 2 of the MCP server plan. One row per token a user creates in
Settings -> Connected apps. Only the SHA-256 of the token is stored (same
pattern as magic_tokens). CASCADE on accounts.id so Art. 17 erasure removes
them; revoked rows are swept after 90 days by services/retention.py.

New table, no lock on existing ones.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0289"
down_revision: str | None = "0288"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mcp_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("token_prefix", sa.String(16), nullable=False),
        sa.Column("scopes", sa.String(200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_mcp_tokens_revoked_after_created",
        ),
    )
    op.create_index("ix_mcp_tokens_account_created", "mcp_tokens", ["account_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_tokens_account_created", table_name="mcp_tokens")
    op.drop_table("mcp_tokens")
