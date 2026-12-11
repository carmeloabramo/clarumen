"""MCP access: per-account admin checkbox + platform kill switch

Revision ID: 0288
Revises: 0287
Create Date: 2026-12-11

Phase 0, PR 1 of the MCP server build plan (docs/13-decisions.md, 2026-12-11).

- `accounts.mcp_access` (bool, default false): an admin ticks "MCP access" per
  user in Admin -> Users. Not tied to plan or payments by design (decided
  2026-12-11). Changes are audited as `mcp_access_changed` auth events.
- `platform_config.mcp_enabled` (bool, default false): the platform-wide kill
  switch in Admin -> Settings. Off = the MCP endpoint answers nobody,
  whatever the per-account flag says.

Both ship off, so merging this changes nothing for any user. Additive,
NOT NULL with a constant default: metadata-only on Postgres 16.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0288"
down_revision: str | None = "0287"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # accounts is read on every authenticated request: fail fast rather than
    # queue behind a long reader (same as 0287).
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "accounts",
        sa.Column("mcp_access", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "platform_config",
        sa.Column("mcp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("platform_config", "mcp_enabled")
    op.drop_column("accounts", "mcp_access")
