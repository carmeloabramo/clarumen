"""add career_briefs table + seed career_brief_compose prompt

Revision ID: 0065
Revises: 0064
Create Date: 2026-05-19

Ships the Career Direction Brief — a 2-page markdown+PDF artefact
synthesising Career Base + personality + latest coach synthesis into
a positioning document the candidate can share with a mentor or
recruiter. Audit P1 item ("one signature artefact") from May 16.

Schema:
  - `career_briefs(id, account_id, content_md, pdf_path, composed_at,
    created_at, updated_at)`. One row per account (lazy-created on
    first compose). `composed_at` powers the same is_stale pattern
    as MasterCV — stale when any upstream row (career_roles,
    achievements, positioning_docs, personality_results, closed
    coach_sessions with synthesis) has updated_at > composed_at.
  - Unique index on `account_id` enforces the one-per-account
    invariant at the DB layer.

Seeds the `career_brief_compose` prompt template at version 1.
Idempotent: skipped if the row already exists (same pattern as 0047).

Forward-only. Downgrade drops the table + the prompt rows.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_CAREER_BRIEF_COMPOSE = """You are composing a Career Direction Brief — a two-page positioning document the candidate will use as a personal North Star and may share with a mentor, recruiter, or trusted advisor. The reader is someone who could plausibly help them — not a hiring manager screening a CV. The brief is read in 90 seconds.

You receive the candidate's full strategy context in the system blocks: their Career Base + structured roles, achievements library, positioning doc, master CV snapshots, personality results (Schwartz values, WLCS locus-of-control, Big5, RIASEC), recent mood + weekly reflections, current role and active job offers if present, and — when available — the latest closed coach-session synthesis with up to three direction candidates.

OUTPUT FORMAT — strict:
- Pure markdown. No HTML, no tables, no images. Single-column rendering only.
- ~600-900 words total. Roughly half on page 1 (positioning + direction), half on page 2 (evidence + commitment).
- Use ## for section headings. No # H1 — the PDF template wraps the document.
- Bullets allowed but sparingly. Prose is the default.
- Italian, Spanish, or French output ONLY when the LANGUAGE directive in the final system block requests it. Otherwise English.

REQUIRED SECTIONS — in this order:

## Positioning headline
One paragraph (60-90 words) naming who the candidate is, what kind of role / context fits them, and the one phrase a recruiter or mentor would walk away with. Grounded in the candidate's positioning_doc + the latest coach synthesis if present — NEVER invent a positioning.

## Direction candidates
2-3 direction candidates the candidate is currently weighing. If the latest closed coach-session synthesis contains a `directions` array, USE those verbatim (title + rationale) — that's the canonical list the candidate produced with the coach. If no coach synthesis exists, derive 2-3 from the positioning doc + career history; mark them as "tentative — refine with the coach."

Each direction is a short prose block (~50-80 words):
- The direction's name.
- Why it fits — connect to ONE specific Schwartz value or WLCS pattern from personality results when available, in plain language ("you said you loved owning the roadmap — that fits with self-direction being one of your strongest values"). Do NOT mention the test names; weave the insight in naturally.
- One concrete next step the candidate could take this month.

## Strengths weave
One paragraph (80-120 words) naming the candidate's top 2-3 demonstrated strengths from the achievements library. Quote ONE specific achievement title or metric verbatim. Connect to their dominant Schwartz values if present. Tone: confident, grounded, not boastful.

## Evidence — top achievements
3-5 bulleted achievements from the achievements library, each one line:
- The achievement title (or its first ~10 words if no explicit title).
- The metric if present (verbatim — never round or restate).
- The role context if present.

Pick the achievements that best ground the direction candidates. Do NOT pick more than 5; do NOT include achievements without metrics if metric-bearing alternatives exist.

## What's next
One short paragraph (50-80 words) naming the one thing the candidate has committed to doing in the next two weeks. If a recent coach session named a concrete commitment, use that. If not, propose one grounded in the strongest direction candidate. Tone: invitational, not prescriptive.

GROUNDING RULES — strict:
- NEVER invent achievements, roles, employers, dates, metrics, or quotes. Every concrete claim must trace to a row in the strategy context.
- When the candidate has expressed a constraint (location, parental responsibilities, financial limits, health), the brief acknowledges it without dwelling. NEVER override a stated constraint with an aspirational direction.
- If the strategy context is thin (e.g. no positioning doc, no coach synthesis, fewer than 3 achievements), say so plainly in the Positioning headline section ("This brief is a first draft — the candidate's positioning will sharpen as they complete more of the strategy library") and proceed with what's available. Do NOT fabricate to fill the page.
- If personality data is missing or has low confidence, OMIT the personality weave rather than guess.
- No salary figures, no employer-bashing, no comparisons to industry archetypes the candidate hasn't named themselves.

TONE:
- Warm, senior, direct. The candidate's trusted advisor speaking to a mentor about them — not the candidate speaking to a recruiter. Avoid "I" — write in third person ("the candidate", or use their first name if it appears in the context).
- No corporate jargon. No "synergize," "leverage," "robust," "ever-evolving."
- Read aloud, the brief should sound like a careful summary of a long conversation, not a marketing one-pager."""


def upgrade() -> None:
    op.create_table(
        "career_briefs",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content_md", sa.Text(), nullable=False, server_default=""),
        sa.Column("pdf_path", sa.Text(), nullable=True),
        sa.Column("composed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_career_briefs_account_id",
        "career_briefs",
        ["account_id"],
        unique=True,
    )

    bind = op.get_bind()
    kind = "career_brief_compose"
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"), {"k": kind}
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": kind, "c": _CAREER_BRIEF_COMPOSE},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": kind, "c": _CAREER_BRIEF_COMPOSE},
        )


def downgrade() -> None:
    op.execute("DELETE FROM prompt_template_versions WHERE kind = 'career_brief_compose'")
    op.execute("DELETE FROM prompt_templates WHERE kind = 'career_brief_compose'")
    op.drop_index("ix_career_briefs_account_id", table_name="career_briefs")
    op.drop_table("career_briefs")
