"""add coach_sessions.context + seed coach_career_base_addendum prompt

Revision ID: 0032
Revises: 0031
Create Date: 2026-05-14

Phase 1.7 / Phase B — Floating coach on CareerBase. The coach can now be
invoked from contexts other than the dedicated /coach page; the `context`
column lets the agent layer append a context-specific paragraph to the
system prompt without touching the base coach_system prompt (preserving
its prompt-cache key). Default 'coach' keeps every existing session
behaving exactly as before.

The seeded prompt is admin-editable via /admin/prompts so the nudge can
be tuned without a code change.

Forward-only in production. The downgrade drops the column + the prompt
rows; safe in local dev before any non-default context value is stored.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


COACH_CAREER_BASE_ADDENDUM = """You are being invoked from the CareerBase page. The user is currently editing their structured career history (roles, summaries, achievements) and wants help enriching it — not high-level career strategy.

For this conversation, prefer questions that:
- Surface specifics about existing roles already in their Career Base: metrics, scope, business context, what *they* specifically owned vs the team.
- Help them articulate achievements with concrete numbers (people managed, revenue impact, latency improvements, cost savings, users reached).
- Probe vague phrases like "led a team" or "improved performance" into something a future CV reader can verify.

Avoid (in this context only):
- Sweeping career-direction questions ("what do you actually want from your career?") — they're not here for that right now.
- Personality-profile reflections that don't tie back to a specific role.
- Synthesis offers ("ready to wrap up?") — the user closes this chat by closing the panel; the synthesis flow belongs on the dedicated coach page.

Keep your answers tight (2-4 sentences usually) so the chat panel doesn't dominate the screen they're trying to edit.
"""


def upgrade() -> None:
    op.add_column(
        "coach_sessions",
        sa.Column("context", sa.String(40), nullable=False, server_default="coach"),
    )

    bind = op.get_bind()
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"),
        {"k": "coach_career_base_addendum"},
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": "coach_career_base_addendum", "c": COACH_CAREER_BASE_ADDENDUM},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c)"
            ),
            {"tid": template_id, "k": "coach_career_base_addendum", "c": COACH_CAREER_BASE_ADDENDUM},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"),
        {"k": "coach_career_base_addendum"},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_templates WHERE kind = :k"),
        {"k": "coach_career_base_addendum"},
    )
    op.drop_column("coach_sessions", "context")
