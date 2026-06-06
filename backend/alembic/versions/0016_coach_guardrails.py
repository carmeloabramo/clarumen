"""add agent_refusals table and coach guardrail config

Revision ID: 0016
Revises: 0015
Create Date: 2026-05-12

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_refusals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("agent", sa.Text, nullable=False),
        sa.Column("raw_input", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("classifier_response", postgresql.JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_agent_refusals_profile_id", "agent_refusals", ["profile_id"])
    op.create_index("ix_agent_refusals_reason", "agent_refusals", ["reason"])

    op.add_column(
        "platform_config",
        sa.Column(
            "coach_max_chars_per_message",
            sa.Integer,
            nullable=False,
            server_default="4000",
        ),
    )
    op.add_column(
        "platform_config",
        sa.Column(
            "coach_max_turns_per_session",
            sa.Integer,
            nullable=False,
            server_default="50",
        ),
    )


def downgrade() -> None:
    op.drop_column("platform_config", "coach_max_turns_per_session")
    op.drop_column("platform_config", "coach_max_chars_per_message")
    op.drop_index("ix_agent_refusals_reason", table_name="agent_refusals")
    op.drop_index("ix_agent_refusals_profile_id", table_name="agent_refusals")
    op.drop_table("agent_refusals")
