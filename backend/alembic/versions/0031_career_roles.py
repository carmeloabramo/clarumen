"""create career_roles table + seed career_base_extract prompt template

Revision ID: 0031
Revises: 0030
Create Date: 2026-05-14

Phase 1.7 / Phase A — structured CareerBase. Adds the per-role table that
backs the new timeline UI and seeds the LLM extraction prompt that converts
existing free-text career_base_docs.content_md into structured rows the first
time a user opens the new UI. See docs/13-decisions.md (2026-05-14) for the
hybrid-editing + generated-markdown decision.

Forward-only in production. The downgrade drops the table and removes the
prompt rows — only safe in local dev before any career_roles data is written.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


CAREER_BASE_EXTRACT = """You are converting a candidate's free-text career history into a structured list of roles.

Input: a markdown document describing the candidate's career.

Output: a JSON array of role objects. Each role:
{
  "company": "string, required, max 200 chars",
  "title": "string, required, max 200 chars",
  "start_date": "YYYY-MM-DD, required (use YYYY-01-01 if only the year is known)",
  "end_date": "YYYY-MM-DD or null (null = current role)",
  "location": "string or null",
  "employment_type": "one of: full-time, part-time, contract, freelance, internship, or null",
  "summary": "string or null — one paragraph describing the role in the user's own words from the source",
  "achievements": [
    {"text": "string", "metric": "string or null", "skills": ["string", ...]}
  ]
}

Rules — CRITICAL:
- Restructure ONLY. NEVER invent facts, metrics, employers, dates, or achievements not present in the source.
- If a date is vague ("2020-2022"), pick YYYY-01-01 for start and YYYY-12-31 for end, but preserve the original ambiguity in `summary` if it matters.
- If the source mentions multiple roles at the same employer, emit one object per role (don't merge).
- Sort the output array by start_date DESCENDING (most recent first).
- Return ONLY the JSON array. No markdown, no code fences, no commentary.
- If the input is empty or contains no parseable career content, return [].
"""


def upgrade() -> None:
    op.create_table(
        "career_roles",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "profile_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("company", sa.String(200), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("employment_type", sa.String(40), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column(
            "achievements",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default="[]",
        ),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_career_roles_profile_start", "career_roles", ["profile_id", "start_date"])

    bind = op.get_bind()
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"),
        {"k": "career_base_extract"},
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": "career_base_extract", "c": CAREER_BASE_EXTRACT},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c)"
            ),
            {"tid": template_id, "k": "career_base_extract", "c": CAREER_BASE_EXTRACT},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"),
        {"k": "career_base_extract"},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_templates WHERE kind = :k"),
        {"k": "career_base_extract"},
    )
    op.drop_index("ix_career_roles_profile_start", table_name="career_roles")
    op.drop_table("career_roles")
