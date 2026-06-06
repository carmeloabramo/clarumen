"""create achievements table + seed achievements_extract prompt

Revision ID: 0034
Revises: 0033
Create Date: 2026-05-14

Phase 1.7 / Phase C — structured achievements. Adds the normalized
achievements table so users can edit per-item (title + context + metric +
skills) instead of one big markdown blob, and seeds the LLM extraction
prompt that converts existing achievement_docs.content_md into structured
rows the first time the user opens the new UI.

Same pattern as 0031 (career_roles): the structured table is the source of
truth; a render helper rebuilds achievement_docs.content_md on every write
so _strategy_context keeps reading the same column and no agent code
changes. See docs/13-decisions.md (2026-05-14, Phase 1.7 hybrid editing
decision) for the rationale.

Forward-only in production. The downgrade drops the table + prompt rows —
safe only in local dev before any achievements data is written.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ACHIEVEMENTS_EXTRACT = """You are converting a candidate's free-text achievement library into a structured list of achievements.

Input: a markdown document with one or more achievements, typically formatted Situation/Action/Impact style.

Output: a JSON array of achievement objects. Each:
{
  "title": "string, required, max 300 chars — short noun phrase naming what was achieved (e.g. 'Led migration of 40-service monolith to microservices')",
  "context": "string or null — the situation/setup, 1-3 sentences",
  "metric": "string or null — quantified outcome (e.g. 'cut p95 latency 60%, saved $180k/yr')",
  "skills": ["string", ...] — 0-6 short skill tags demonstrated by this achievement (e.g. 'systems design', 'cross-functional leadership')
}

Rules — CRITICAL:
- Restructure ONLY. NEVER invent achievements, metrics, employers, or skills not present in the source.
- If the source contains one achievement spanning multiple paragraphs, emit one object.
- If the source contains multiple distinct achievements under one heading, emit one object per achievement.
- The `title` is your synthesis — pull out the strongest one-line framing the source supports. Don't pad with adjectives.
- `metric` only when the source has a number, percentage, currency figure, scale, or time-to-X. If no number is present, set to null — do not fabricate.
- `skills` are tags inferred from what the achievement demonstrates. Pull from the source's own vocabulary where it uses it; otherwise use plain professional terms. Maximum 6.
- Return ONLY the JSON array. No markdown, no code fences, no commentary.
- If the input is empty or contains no parseable achievement content, return [].
"""


def upgrade() -> None:
    op.create_table(
        "achievements",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "role_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("career_roles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("metric", sa.Text(), nullable=True),
        sa.Column(
            "skills",
            sa.dialects.postgresql.ARRAY(sa.String()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_achievements_account_created", "achievements", ["account_id", "created_at"])
    op.create_index("ix_achievements_role", "achievements", ["role_id"])

    bind = op.get_bind()
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"),
        {"k": "achievements_extract"},
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": "achievements_extract", "c": ACHIEVEMENTS_EXTRACT},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c)"
            ),
            {"tid": template_id, "k": "achievements_extract", "c": ACHIEVEMENTS_EXTRACT},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"),
        {"k": "achievements_extract"},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_templates WHERE kind = :k"),
        {"k": "achievements_extract"},
    )
    op.drop_index("ix_achievements_role", table_name="achievements")
    op.drop_index("ix_achievements_account_created", table_name="achievements")
    op.drop_table("achievements")
