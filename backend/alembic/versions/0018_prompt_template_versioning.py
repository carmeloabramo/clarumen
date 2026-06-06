"""prompt template versioning

Revision ID: 0018
Revises: 0017
Create Date: 2026-05-12

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "prompt_templates",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    op.create_table(
        "prompt_template_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("prompt_templates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_by_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.UniqueConstraint("template_id", "version", name="uq_prompt_version"),
    )
    op.create_index(
        "ix_prompt_template_versions_template_created",
        "prompt_template_versions",
        ["template_id", sa.text("created_at DESC")],
    )

    op.execute(
        """
        INSERT INTO prompt_template_versions (id, template_id, kind, version, content, created_at)
        SELECT gen_random_uuid(), id, kind, 1, content, updated_at
        FROM prompt_templates
        """
    )


def downgrade() -> None:
    op.drop_index(
        "ix_prompt_template_versions_template_created",
        table_name="prompt_template_versions",
    )
    op.drop_table("prompt_template_versions")
    op.drop_column("prompt_templates", "version")
