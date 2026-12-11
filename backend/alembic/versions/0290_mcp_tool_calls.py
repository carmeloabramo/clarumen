"""mcp_tool_calls: audit row per MCP tool call

Revision ID: 0290
Revises: 0289
Create Date: 2026-12-11

Phase 0, PR 3 of the MCP server plan. Account, token, tool name, ok, error
code and latency for every call to the /mcp endpoint. No arguments or results
are stored. CASCADE on accounts.id, SET NULL on mcp_tokens.id; swept after 90
days by services/retention.py.

New table, no lock on existing ones.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0290"
down_revision: str | None = "0289"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mcp_tool_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "token_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("mcp_tokens.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tool", sa.String(60), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(40), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_mcp_tool_calls_account_created", "mcp_tool_calls", ["account_id", "created_at"]
    )
    op.create_index("ix_mcp_tool_calls_created", "mcp_tool_calls", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_tool_calls_created", table_name="mcp_tool_calls")
    op.drop_index("ix_mcp_tool_calls_account_created", table_name="mcp_tool_calls")
    op.drop_table("mcp_tool_calls")
