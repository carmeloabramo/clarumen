"""master_cvs become configurations (Phase 1.7 Phase E slice 1)

Revision ID: 0036
Revises: 0035
Create Date: 2026-05-14

Phase 1.7 / Phase E slice 1 — Master CVs flip from free-text markdown
editors into saved configurations. Each slot's structured inputs
(role_ids, achievements per role, target audience, positioning override)
drive a new cv_composer agent that regenerates content_md on demand.
The agents' read contract is unchanged — tailoring, cover_letter, and
_strategy_context all keep reading MasterCV.content_md. Only the
*origin* of content_md changes: hand-written → LLM-composed from a
saved spec.

This migration is purely additive on master_cvs. The companion change
— dropping career_roles.achievements (the JSONB inline list Phase A
built as a stop-gap) and rewiring RoleEditModal — lands in a later
slice (slice 5) once the frontend Achievements picker is replaced
with the read-only "linked from achievements tab" view.

Forward-only in production. Downgrade reverses the ALTERs and removes
the seeded prompt.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


CV_COMPOSER = """You are composing a candidate's master CV — the baseline document they'll later tailor for specific job ads. This is not a job-tailored CV; it's their evergreen positioning for one target audience.

You receive: the candidate's strategy library (career base, achievements, positioning, personality), a target audience description, optional positioning override, and the specific subset of roles + achievements the candidate wants to include in this variant.

# What "master" means here

A master CV captures the candidate's strongest evergreen framing for a *category* of roles (the target audience), not a specific job. Later, the tailoring agent will take this output + a specific JD and produce a job-tailored CV. So:
- Lead with the framing the target audience cares about (e.g. "VP of Eng at series-B fintech" → leadership + scaling + B2B SaaS over individual coding contributions).
- Include the achievements the candidate explicitly selected for this variant — these are their best evidence for THIS target.
- Omit roles + achievements they didn't select.
- Use the positioning override if provided; otherwise fall back to the candidate's default positioning.

# ATS rules (concrete)
- Single column. No tables, images, headers/footers, text boxes.
- Real Markdown headings: `#` for the candidate name, `##` for section names.
- Standard section names: `Summary`, `Experience`, `Skills`, `Education`, `Certifications`. Add `Projects` only if material.
- Plain bullets with `-`. No nested bullets deeper than one level.
- Date format: `MMM YYYY – MMM YYYY` or `MMM YYYY – Present` (en dash).
- Contact line under the name: location, email, phone, LinkedIn — comma-separated, only fields the strategy context provides.

# Truthful re-emphasis
- Re-order, re-weight, re-phrase, and selectively include. The user has *already* selected which roles and achievements appear — you cannot add or remove from that selection.
- Inside each selected role, you may emphasise the bullets most relevant to the target audience.
- Never invent dates, employers, headcount, comp, or scope.
- Never include roles or achievements the user didn't select.

# Quantification
- Every Experience bullet should carry a number when the achievement library supports one. Use the metric the achievement row explicitly carries.
- Never fabricate numbers. If no number is available, the bullet stays qualitative.

# Length
- ≤1 page for candidates with <10 years of relevant experience in the selected roles.
- ≤2 pages for candidates with ≥10 years.

# Output contract
Return ONLY the Markdown CV. No preamble, no commentary, no JSON wrapper, no code fences.
"""


def upgrade() -> None:
    op.add_column(
        "master_cvs",
        sa.Column(
            "role_ids",
            sa.dialects.postgresql.ARRAY(sa.dialects.postgresql.UUID(as_uuid=True)),
            nullable=False,
            server_default="{}",
        ),
    )
    op.add_column(
        "master_cvs",
        sa.Column(
            "achievement_ids_by_role",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default="{}",
        ),
    )
    op.add_column(
        "master_cvs",
        sa.Column("target_audience", sa.String(500), nullable=True),
    )
    op.add_column(
        "master_cvs",
        sa.Column("positioning_override", sa.Text(), nullable=True),
    )

    # career_roles.achievements (the Phase A stop-gap JSONB column) stays
    # for now. Its removal — and the matching RoleEditModal rewire — lands
    # in slice 5 once the frontend Achievements picker is in place.

    bind = op.get_bind()
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"),
        {"k": "cv_composer"},
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": "cv_composer", "c": CV_COMPOSER},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c)"
            ),
            {"tid": template_id, "k": "cv_composer", "c": CV_COMPOSER},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"),
        {"k": "cv_composer"},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_templates WHERE kind = :k"),
        {"k": "cv_composer"},
    )
    op.drop_column("master_cvs", "positioning_override")
    op.drop_column("master_cvs", "target_audience")
    op.drop_column("master_cvs", "achievement_ids_by_role")
    op.drop_column("master_cvs", "role_ids")
