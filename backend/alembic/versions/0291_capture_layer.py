"""capture layer: user_notes, external_test_results, profile:write scope

Revision ID: 0291
Revises: 0290
Create Date: 2026-12-11

MCP plan Phase 1a, PR 4. Two durable stores for what users save from their
own AI (and later the coach): notes (optionally on a job's timeline) and
results of tests taken outside Clarumen. Both CASCADE with the account; a job
note CASCADEs with its job. Notes are kept until the user deletes them.

Adds `platform_config.mcp_daily_job_cap` (default 15, owner decision
2026-12-11): jobs an outside AI may add per user per day. The website is not
capped.

Also gives existing all-scope MCP tokens the new `profile:write` scope, so a
token made before this release can save notes without being recreated.

New tables only; the token update touches a handful of rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0291"
down_revision: str | None = "0290"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_ALL = "profile:read jobs:read jobs:write"
_NEW_ALL = "profile:read profile:write jobs:read jobs:write"


def _common() -> list[sa.Column]:
    return [
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("client_name", sa.String(80), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "user_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        *_common(),
    )
    op.create_index("ix_user_notes_account_created", "user_notes", ["account_id", "created_at"])
    op.create_index("ix_user_notes_job", "user_notes", ["job_id"])

    op.create_table(
        "external_test_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("test_name", sa.String(120), nullable=False),
        sa.Column("provider", sa.String(120), nullable=True),
        sa.Column("taken_on", sa.Date(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("scores", postgresql.JSONB(), nullable=True),
        *_common(),
    )
    op.create_index(
        "ix_external_test_results_account_created",
        "external_test_results",
        ["account_id", "created_at"],
    )

    op.execute(
        sa.text("UPDATE mcp_tokens SET scopes = :new WHERE scopes = :old").bindparams(
            new=_NEW_ALL, old=_OLD_ALL
        )
    )

    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "platform_config",
        sa.Column("mcp_daily_job_cap", sa.Integer(), nullable=False, server_default="15"),
    )


def downgrade() -> None:
    op.drop_column("platform_config", "mcp_daily_job_cap")
    op.execute(
        sa.text("UPDATE mcp_tokens SET scopes = :old WHERE scopes = :new").bindparams(
            new=_NEW_ALL, old=_OLD_ALL
        )
    )
    op.execute(
        sa.text(
            "UPDATE mcp_tokens SET scopes = trim(both ' ' from replace(scopes, 'profile:write', ''))"
        )
    )
    op.drop_index("ix_external_test_results_account_created", table_name="external_test_results")
    op.drop_table("external_test_results")
    op.drop_index("ix_user_notes_job", table_name="user_notes")
    op.drop_index("ix_user_notes_account_created", table_name="user_notes")
    op.drop_table("user_notes")
