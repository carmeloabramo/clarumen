"""platform model: centralised key, global prompts, admin, subscription, usage ledger

Revision ID: 0011
Revises: 0010
Create Date: 2026-05-10

"""
import os
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    # ── profiles: add admin + subscription columns, drop per-profile LLM config ──
    op.add_column("profiles", sa.Column("is_admin", sa.Boolean, nullable=False, server_default="false"))
    op.add_column("profiles", sa.Column("subscription_status", sa.String(20), nullable=False, server_default="active"))
    op.drop_column("profiles", "llm_api_key_encrypted")
    op.drop_column("profiles", "llm_provider")
    op.drop_column("profiles", "llm_model")

    # ── prompt_templates: make global (drop profile_id, unique on kind alone) ──
    # Keep the most-recently-updated row per kind; delete the rest.
    bind.execute(sa.text("""
        DELETE FROM prompt_templates
        WHERE id NOT IN (
            SELECT DISTINCT ON (kind) id
            FROM prompt_templates
            ORDER BY kind, updated_at DESC
        )
    """))
    op.drop_constraint("uq_prompt_kind", "prompt_templates", type_="unique")
    op.drop_constraint("prompt_templates_profile_id_fkey", "prompt_templates", type_="foreignkey")
    op.drop_column("prompt_templates", "profile_id")
    op.create_unique_constraint("uq_prompt_kind_global", "prompt_templates", ["kind"])

    # Seed any kinds that don't exist yet.
    from app.services.seed import DEFAULT_PROMPTS
    for kind, content in DEFAULT_PROMPTS.items():
        bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, updated_at) "
                "VALUES (gen_random_uuid(), :kind, :content, now()) "
                "ON CONFLICT (kind) DO NOTHING"
            ),
            {"kind": kind, "content": content},
        )

    # ── llm_usage table ──
    op.create_table(
        "llm_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("profile_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent", sa.String(40), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("input_tokens", sa.Integer, nullable=False),
        sa.Column("output_tokens", sa.Integer, nullable=False),
        sa.Column("cost_cents", sa.Integer, nullable=False),
        sa.Column("latency_ms", sa.Integer, nullable=False),
        sa.Column("ok", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_llm_usage_profile", "llm_usage", ["profile_id", "created_at"])
    op.create_index("ix_llm_usage_agent", "llm_usage", ["agent", "created_at"])
    op.create_index("ix_llm_usage_created", "llm_usage", ["created_at"])

    # ── bootstrap admin from env var ──
    admin_name = os.environ.get("ADMIN_BOOTSTRAP_PROFILE_NAME", "")
    if admin_name:
        bind.execute(
            sa.text("UPDATE profiles SET is_admin = true WHERE name = :name"),
            {"name": admin_name},
        )


def downgrade() -> None:
    op.drop_index("ix_llm_usage_created", "llm_usage")
    op.drop_index("ix_llm_usage_agent", "llm_usage")
    op.drop_index("ix_llm_usage_profile", "llm_usage")
    op.drop_table("llm_usage")

    op.drop_constraint("uq_prompt_kind_global", "prompt_templates", type_="unique")
    op.add_column("prompt_templates", sa.Column(
        "profile_id", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=True,
    ))
    op.create_unique_constraint("uq_prompt_kind", "prompt_templates", ["profile_id", "kind"])

    op.drop_column("profiles", "subscription_status")
    op.drop_column("profiles", "is_admin")
    op.add_column("profiles", sa.Column("llm_model", sa.String(100), nullable=False, server_default="claude-opus-4-7"))
    op.add_column("profiles", sa.Column("llm_provider", sa.String(20), nullable=False, server_default="anthropic"))
    op.add_column("profiles", sa.Column("llm_api_key_encrypted", sa.LargeBinary, nullable=True))
