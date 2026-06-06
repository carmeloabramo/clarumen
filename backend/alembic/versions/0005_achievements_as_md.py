"""achievements as a single markdown doc per profile

Revision ID: 0005
Revises: 0004
Create Date: 2026-05-09

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "achievement_docs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column("content_md", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT profile_id, theme, situation, action, impact, bullets_md "
            "FROM achievements ORDER BY profile_id, updated_at DESC"
        )
    ).fetchall()

    docs: dict[str, list[str]] = {}
    for r in rows:
        pid = str(r.profile_id)
        block = (
            f"## {r.theme or '(no theme)'}\n\n"
            f"**Situation:** {r.situation}\n\n"
            f"**Action:** {r.action}\n\n"
            f"**Impact:** {r.impact}\n\n"
            f"{r.bullets_md}".rstrip()
        )
        docs.setdefault(pid, []).append(block)

    profile_ids = bind.execute(sa.text("SELECT id FROM profiles")).fetchall()
    for (pid,) in profile_ids:
        blocks = docs.get(str(pid), [])
        content = "\n\n---\n\n".join(blocks) if blocks else ""
        bind.execute(
            sa.text(
                "INSERT INTO achievement_docs (id, profile_id, content_md) "
                "VALUES (gen_random_uuid(), :pid, :c)"
            ),
            {"pid": pid, "c": content},
        )

    op.drop_table("achievements")


def downgrade() -> None:
    op.create_table(
        "achievements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("theme", sa.String(120), nullable=False, server_default=""),
        sa.Column("situation", sa.Text, nullable=False, server_default=""),
        sa.Column("action", sa.Text, nullable=False, server_default=""),
        sa.Column("impact", sa.Text, nullable=False, server_default=""),
        sa.Column("bullets_md", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.drop_table("achievement_docs")
