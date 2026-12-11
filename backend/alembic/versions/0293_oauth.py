"""oauth: OAuth 2.1 clients, codes, grants and tokens for the MCP server

Revision ID: 0293
Revises: 0292
Create Date: 2026-12-11

Phase 1b, PR 8 of the MCP server plan. Clarumen becomes the authorization
server for /mcp so claude.ai and ChatGPT can connect through a consent screen.
See app/models/oauth.py. Codes, grants and tokens CASCADE on accounts.id;
tokens CASCADE on their grant. Only SHA-256 hashes of codes, secrets and
tokens are stored. mcp_tool_calls gains grant_id (SET NULL) so OAuth calls are
audited like personal-token calls.

New tables plus one nullable column; lock_timeout keeps the ALTER from queueing
behind a long transaction.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0293"
down_revision: str | None = "0292"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = postgresql.UUID(as_uuid=True)


def _now() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "oauth_clients",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("client_id", sa.String(64), nullable=False, unique=True),
        sa.Column("client_name", sa.String(100), nullable=False),
        sa.Column("client_uri", sa.Text(), nullable=True),
        sa.Column("redirect_uris", postgresql.JSONB(), nullable=False),
        sa.Column("token_endpoint_auth_method", sa.String(30), nullable=False),
        sa.Column("client_secret_hash", sa.String(64), nullable=True),
        _now(),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "token_endpoint_auth_method IN ('none','client_secret_post','client_secret_basic')",
            name="ck_oauth_clients_auth_method",
        ),
    )
    op.create_table(
        "oauth_codes",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("code_hash", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "client_pk",
            _UUID,
            sa.ForeignKey("oauth_clients.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id", _UUID, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("scopes", sa.String(200), nullable=False),
        sa.Column("code_challenge", sa.String(128), nullable=False),
        sa.Column("resource", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        _now(),
    )
    op.create_table(
        "oauth_grants",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "account_id", _UUID, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "client_pk",
            _UUID,
            sa.ForeignKey("oauth_clients.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scopes", sa.String(200), nullable=False),
        _now(),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_oauth_grants_live",
        "oauth_grants",
        ["account_id", "client_pk"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "oauth_tokens",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "grant_id",
            _UUID,
            sa.ForeignKey("oauth_grants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _now(),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('access','refresh')", name="ck_oauth_tokens_kind"),
    )
    op.create_index("ix_oauth_tokens_grant", "oauth_tokens", ["grant_id"])
    op.create_index("ix_oauth_tokens_expires", "oauth_tokens", ["expires_at"])
    op.add_column(
        "mcp_tool_calls",
        sa.Column(
            "grant_id",
            _UUID,
            sa.ForeignKey("oauth_grants.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("mcp_tool_calls", "grant_id")
    op.drop_index("ix_oauth_tokens_expires", table_name="oauth_tokens")
    op.drop_index("ix_oauth_tokens_grant", table_name="oauth_tokens")
    op.drop_table("oauth_tokens")
    op.drop_index("uq_oauth_grants_live", table_name="oauth_grants")
    op.drop_table("oauth_grants")
    op.drop_table("oauth_codes")
    op.drop_table("oauth_clients")
