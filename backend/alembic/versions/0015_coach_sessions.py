"""add coach_sessions table

Revision ID: 0015
Revises: 0014
Create Date: 2026-05-11

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coach_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("messages", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("phase", sa.Text, nullable=False, server_default="chat"),
        sa.Column("focus_notes", sa.Text, nullable=False, server_default=""),
        sa.Column("synthesis", postgresql.JSONB, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_coach_sessions_profile_id", "coach_sessions", ["profile_id"])


def downgrade() -> None:
    op.drop_index("ix_coach_sessions_profile_id", table_name="coach_sessions")
    op.drop_table("coach_sessions")
