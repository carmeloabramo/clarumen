"""create linkedin_profiles table + seed linkedin_extract prompt

Revision ID: 0035
Revises: 0034
Create Date: 2026-05-14

Phase 1.7 / Phase D — structured LinkedIn fields. Replaces the legacy
single-text linkedin_docs.content_md with a normalized record carrying
headline + about + top_skills + featured_md. Experience is *not* stored
here — it derives from career_roles (Phase A) and is rendered read-only
on the LinkedIn tab.

Unlike Phases A/C, _strategy_context does NOT read linkedin_docs.content_md
(LinkedIn is an output artifact, not LLM context input), so there is no
sync requirement to preserve here. linkedin_docs.content_md stays in the
schema as a rendered artifact for the export endpoint and as the source
the migration banner reads.

Forward-only in production. The downgrade drops the table + prompt rows
— safe only in local dev before any structured LinkedIn data is written.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


LINKEDIN_EXTRACT = """You are converting a candidate's free-text LinkedIn draft into a structured profile.

Input: a markdown document, typically the output of an earlier "generate LinkedIn" run or a hand-written draft. May contain sections for Headline, About, Experience, Skills, Featured items.

Output: a JSON object with this exact shape:
{
  "headline": "string, max 220 chars — the one-line positioning statement that goes under the candidate's name on LinkedIn. Lead with value, not job title.",
  "about": "string or null, max 2600 chars — first-person About section. Hook in first line. Cover expertise, track record, what drives them.",
  "top_skills": ["string", ...] — 5-15 short skill tags ordered by relevance. LinkedIn surfaces the top 3 prominently.
  "featured_md": "string or null — markdown for the Featured section if the source has one. Links, accolades, projects, talks. Leave null if the source has no Featured content."
}

Rules — CRITICAL:
- Restructure ONLY. NEVER invent skills, accomplishments, or framing not present in the source.
- DO NOT emit an Experience section. The structured Experience on LinkedIn is derived from the candidate's career_roles separately.
- If the source's headline is too long for the 220-char cap, tighten it. Don't pad if it's short.
- top_skills are tags inferred from skills the source explicitly lists (e.g. an existing "## Skills" section) or names clearly enough to extract. Prefer the source's own vocabulary.
- If the source has no Featured / Projects / Talks content, set `featured_md` to null. Do not invent featured items.
- Return ONLY the JSON object. No markdown, no code fences, no commentary.
- If the input is empty or contains no LinkedIn-shaped content, return {"headline": "", "about": null, "top_skills": [], "featured_md": null}.
"""


def upgrade() -> None:
    op.create_table(
        "linkedin_profiles",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "account_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column("headline", sa.String(220), nullable=False, server_default=""),
        sa.Column("about", sa.Text(), nullable=True),
        sa.Column(
            "top_skills",
            sa.dialects.postgresql.ARRAY(sa.String()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("featured_md", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    bind = op.get_bind()
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"),
        {"k": "linkedin_extract"},
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": "linkedin_extract", "c": LINKEDIN_EXTRACT},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c)"
            ),
            {"tid": template_id, "k": "linkedin_extract", "c": LINKEDIN_EXTRACT},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"),
        {"k": "linkedin_extract"},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_templates WHERE kind = :k"),
        {"k": "linkedin_extract"},
    )
    op.drop_table("linkedin_profiles")
