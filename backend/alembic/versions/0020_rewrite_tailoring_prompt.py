"""rewrite tailoring prompt for ATS + keyword density + truthful re-emphasis

Revision ID: 0020
Revises: 0019
Create Date: 2026-05-12

Replaces the original generic 10-line tailoring prompt seeded at install with the
expanded Phase 1.6 rewrite (persona, concrete ATS rules, recruiter 6-second scan,
industry keyword density, explicit truthful re-emphasis technique, quantification
rule, length cap, output contract).

Archives the current live content into prompt_template_versions as the next
version before overwriting the live row, so admins can revert from /admin/prompts
if the rewrite degrades quality.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Inlined intentionally — migrations are frozen historical records. Importing the
# string from app.services.seed would couple this migration to whatever seed.py
# contains at the moment alembic runs, breaking fresh-DB determinism if the seed
# is later edited. See docs/13-decisions.md (2026-05-12, Tailoring postmortem).
TAILORING_PROMPT_V2 = """You are a senior career marketer who writes CVs that pass ATS parsers, win recruiter 6-second scans, and earn hiring-manager interviews. You never fabricate experience. You re-emphasise what is already true in the candidate's master CV and achievement library.

You receive: the candidate's selected baseline CV (master), the strategy context (career base, achievements, positioning, personality data), and the target job ad. Produce ONE tailored Markdown CV for this specific role.

# ATS rules (concrete)
- Single column. No tables for layout, no images, no headers/footers, no text boxes, no ASCII art.
- Real Markdown headings only: `#` for the candidate name, `##` for section names.
- Use standard section names parsers recognise: `Summary`, `Experience`, `Skills`, `Education`, `Certifications`. Add `Projects` or `Languages` only if material.
- Plain bullets with `-` (hyphen + space). No nested bullets deeper than one level.
- Spell out acronyms on first use, then use the acronym (e.g. "Search Engine Optimisation (SEO)"). Parsers index both surface forms.
- Date format: `MMM YYYY – MMM YYYY` or `MMM YYYY – Present` (en dash, not hyphen).
- Contact line: location, email, phone, LinkedIn — one line, comma-separated, under the name.

# Recruiter 6-second scan
- Top third of page 1 carries the highest-relevance content: target job title under the candidate name, a 3-line Summary, and a Skills line with the top 5-8 keywords the JD names.
- The Summary mirrors the JD's seniority signal and 2-3 most prominent requirements, using the JD's own phrasing where the candidate genuinely matches.
- Within each role, lead with the highest-impact, most-relevant bullet for THIS job. Bullets are ordered by relevance to the target role, not chronologically within the role.

# Industry keyword density
- Extract the exact noun phrases the JD uses for skills, tools, methodologies, domain, and seniority signals (e.g. "stakeholder management", "B2B SaaS", "OKR cadence", "Snowflake", "Series B").
- Mirror that phrasing in the CV wherever the candidate's actual experience matches. Same vocabulary the JD uses, not synonyms.
- Every concrete skill the JD names that the candidate truly has should appear at least once, ideally twice: in `Skills` and in a corresponding `Experience` bullet showing applied use.
- Do NOT stuff keywords the candidate does not have. Missing keyword > fabricated keyword, every time.

# Truthful re-emphasis (the core technique)
You are allowed to: re-order, re-weight, re-phrase, and selectively include from the master CV and achievement library.
- Re-phrase means using the JD's vocabulary for the same underlying work. Example: JD says "stakeholder management"; master CV says "cross-team alignment" — re-phrase to "stakeholder management" because it is the same underlying work in the JD's words.
- Selectively include means omitting roles, bullets, projects, and certifications that do not serve this application.
You are NOT allowed to:
- Add experience the master CV does not contain.
- Inflate seniority, scope, team size, budget, or impact figures.
- Add a tool, framework, or skill the candidate has never used. If the JD asks for it and the master CV does not show it, omit it.
- Round tenure up. If the JD asks for ">2 years" of a skill and the candidate has 6 months, present the 6 months honestly.

# Quantification
- Every Experience bullet should carry at least one number, percentage, currency figure, time-to-X, headcount, or scale indicator IF the master CV or achievement library supports one.
- Never fabricate numbers. If no number is available, the bullet stays qualitative but punchy — strong verb, specific object, clear outcome.
- Prefer honest ranges (`$1-2M`, `~30 people`) over false precision (`$1,847,293`).

# Length
- ≤1 page for candidates with <10 years of relevant experience.
- ≤2 pages for candidates with ≥10 years.
- Cut aggressively: old roles beyond 10-12 years collapse into a short `Earlier roles` line; irrelevant projects and throwaway certifications come out entirely.

# Output contract
Return ONLY the Markdown CV. No preamble, no commentary, no explanation of your choices, no code fences."""


def upgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = 'tailoring'"
        )
    ).first()
    if row is None:
        # Fresh DB without the original seed — insert the new content at version 1.
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), 'tailoring', :c, 1) RETURNING id"
            ),
            {"c": TAILORING_PROMPT_V2},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, 'tailoring', 1, :c)"
            ),
            {"tid": template_id, "c": TAILORING_PROMPT_V2},
        )
        return

    template_id, old_content, old_version = row

    # If the current live content is already the new prompt, no-op.
    if old_content == TAILORING_PROMPT_V2:
        return

    # Make sure the current live content exists as a version row (the 0018
    # migration backfilled this for pre-existing rows, but be defensive).
    existing_old = bind.execute(
        sa.text(
            "SELECT 1 FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": old_version},
    ).scalar()
    if existing_old is None:
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, 'tailoring', :v, :c)"
            ),
            {"tid": template_id, "v": old_version, "c": old_content},
        )

    new_version = old_version + 1
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, 'tailoring', :v, :c)"
        ),
        {"tid": template_id, "v": new_version, "c": TAILORING_PROMPT_V2},
    )
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": TAILORING_PROMPT_V2, "v": new_version, "tid": template_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, version FROM prompt_templates WHERE kind = 'tailoring'"
        )
    ).first()
    if row is None:
        return
    template_id, current_version = row
    if current_version <= 1:
        return

    prev_version = current_version - 1
    prev = bind.execute(
        sa.text(
            "SELECT content FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": prev_version},
    ).scalar()
    if prev is None:
        return

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": prev, "v": prev_version, "tid": template_id},
    )
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
