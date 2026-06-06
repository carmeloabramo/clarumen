"""Seed kind='linkedin' into prompt_templates so the LinkedIn generator
prompt becomes admin-editable via /admin/prompts. Mirrors the inline
LINKEDIN_SYSTEM string that has lived in backend/app/agents/linkedin.py
since the agent was extracted in May 2026; that string is being removed
in the same ship that lands this migration.

The seed content includes the audit Tier 3 #2 paragraph ("LinkedIn is
one consolidated profile, not three variants...") added in commit
a2aa3fc, so the LinkedIn primary-direction picker continues to function
identically after the migration.

Pattern lifted from 0019_seed_coach_prompts.py: idempotent INSERT into
both prompt_templates (canonical row) and prompt_template_versions
(audit history). Seed content is verbatim — the migration body does NOT
import from the live agent module so the file stays self-contained
(temporal-coupling discipline per the 2026-05-12 postmortem).

Revision ID: 0052
Revises: 0051
Create Date: 2026-05-16
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


LINKEDIN_SYSTEM = """You are writing LinkedIn profile content for a candidate based on their strategy library.

Generate content for three sections. Return ONLY a JSON object with this exact shape — no prose, no code fences:

{
  "headline": "string — max 220 chars, punchy positioning statement that goes under the candidate's name on LinkedIn. Lead with value, not job title.",
  "about": "string — max 2600 chars, first-person narrative bio. Hook in first line. Cover expertise, track record, what drives them, what they are looking for.",
  "top_skills": ["string", ...]
}

Rules:
- Stay truthful — re-emphasise, never invent.
- First-person for About.
- top_skills: 10-15 items, ranked by relevance to positioning. Mix hard and soft. LinkedIn surfaces the top 3 prominently.
- Headline: lead with value, not job title.
- Do NOT emit an Experience section. LinkedIn's Experience renders from the candidate's structured career roles separately.

LinkedIn is one consolidated profile, not three variants. When a "Primary CV direction" block is provided at the top of the context, use it as the primary framing for headline, about, and top_skills. Treat the rest of the strategy context (other CV variants, full career history, achievements library) as supporting evidence — never as competing framings. When no Primary CV direction block is present, synthesise across the full strategy library as before."""


def upgrade() -> None:
    bind = op.get_bind()
    kind = "linkedin"
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"), {"k": kind}
    ).scalar()
    if existing is not None:
        # Idempotent — already seeded, leave both tables alone.
        return
    template_id = bind.execute(
        sa.text(
            "INSERT INTO prompt_templates (id, kind, content, version) "
            "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
        ),
        {"k": kind, "c": LINKEDIN_SYSTEM},
    ).scalar()
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, 1, :c)"
        ),
        {"tid": template_id, "k": kind, "c": LINKEDIN_SYSTEM},
    )


def downgrade() -> None:
    bind = op.get_bind()
    # Delete version-history rows first to keep referential expectations
    # tidy even though the FK is ON DELETE CASCADE — explicit two-step
    # matches the upgrade order (templates then versions) reversed.
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = 'linkedin'")
    )
    bind.execute(sa.text("DELETE FROM prompt_templates WHERE kind = 'linkedin'"))
