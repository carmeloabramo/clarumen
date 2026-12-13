"""profile_preferences.origin also allows 'mcp'

Revision ID: 0296
Revises: 0295
Create Date: 2026-12-13

MCP plan PR 14: the `suggest_preference` tool files a preference an outside
app heard from the user as `status='suggested', origin='mcp'`. Like the
nightly pass's suggestions, it reaches no prompt until the user confirms it
on Your profile.

Forward-only in production; downgrade deletes MCP-origin rows first.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0296"
down_revision: str | None = "0295"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("profile_preferences_origin_check", "profile_preferences", type_="check")
    op.create_check_constraint(
        "profile_preferences_origin_check",
        "profile_preferences",
        "origin IN ('user','nightly','coach','mcp')",
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM profile_preferences WHERE origin = 'mcp'"))
    op.drop_constraint("profile_preferences_origin_check", "profile_preferences", type_="check")
    op.create_check_constraint(
        "profile_preferences_origin_check",
        "profile_preferences",
        "origin IN ('user','nightly','coach')",
    )
