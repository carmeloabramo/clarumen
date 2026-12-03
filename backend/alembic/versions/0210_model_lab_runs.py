"""model lab runs (admin LLM comparison via OpenRouter)

Revision ID: 0210
Revises: 0209
Create Date: 2026-12-03

One row per comparison the admin runs in Admin -> Model lab: the prompt (a
prompt_templates kind or a pasted system prompt), the test input, and one
result per model (output, latency, tokens, cost in USD) in `results` JSONB.
Test inputs only — OpenRouter routes to providers outside the EU, so the page
tells the admin never to paste real user data. Not account-scoped beyond the
admin who ran it (FK SET NULL). Forward-only in production; downgrade drops
the table for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0210"
down_revision: str | None = "0209"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_lab_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("prompt_kind", sa.String(64), nullable=True),
        sa.Column("system_prompt", sa.Text, nullable=False),
        sa.Column("user_input", sa.Text, nullable=False),
        sa.Column("results", postgresql.JSONB, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_model_lab_runs_created_at", "model_lab_runs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_model_lab_runs_created_at", table_name="model_lab_runs")
    op.drop_table("model_lab_runs")
