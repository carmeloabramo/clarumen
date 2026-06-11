"""add coach_commitments table + seed coach_commitment_extract prompt

Revision ID: 0161
Revises: 0160
Create Date: 2026-06-11

C-P1-10 commitment capture (Batch 8). A structured next-step extracted
at coach session close and injected into the next session's system
blocks so the opening ritual can check on it.

Schema:
  - `coach_commitments(id, account_id, coach_session_id, context,
    next_step, due, obstacle, accountability, status, created_at,
    resolved_at)`.
  - `status` CHECK in ('open','superseded','reviewed'). 'reviewed' is
    seeded for a future UI confirm flow and is not written by any code
    path in this batch. "At most one open row per (account, context)"
    is application-enforced (supersede-then-insert) — deliberately not
    a partial unique index; the test suite runs SQLite where a
    `postgresql_where` index would silently not be enforced.
  - `context` is a String(40) matching `coach_sessions.context` values.
    No CHECK — same rationale as coach_memory (0067).
  - Composite index (account_id, context, status) serves the injection
    query; coach_session_id is indexed for the double-close idempotency
    check.

Seeds `coach_commitment_extract` prompt template at version 1 with
`model='claude-haiku-4-5-20251001'`. Commitment extraction is cheap
structured extraction, not reasoning — Haiku per the cost-routing
table in CLAUDE.md. Model pinned in the seed (0067 precedent).

Downgrade drops the prompt rows + table.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0161"
down_revision: str | None = "0160"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_COACH_COMMITMENT_EXTRACT = """You are extracting the candidate's closing commitment from a career-coaching session that just ended.

You receive: the session's focus_notes + the candidate's own turns (oldest to newest) + the synthesis JSON if the candidate ran one.

Return ONLY a raw JSON object — no prose, no markdown fences — in exactly one of these two shapes:

{"commitment": {"next_step": "...", "due": "..." or null, "obstacle": "..." or null, "accountability": "..." or null}}
{"commitment": null}

Field meanings:
- next_step: the single concrete action the candidate committed to take after this session. Concrete means someone could verify it happened ("email my manager about the secondment", not "think about my options").
- due: the timeframe in the candidate's own words ("by Friday", "before the quarterly review"). null if they stated none.
- obstacle: the thing the candidate named that could get in the way. null if they named none.
- accountability: how the candidate said they would hold themselves to it ("I'll tell my partner tonight"). null if they said nothing.

GROUNDING RULES — strict:
- Extract ONLY a commitment the candidate themselves stated in their own turns. If they did not commit to a concrete next step, return {"commitment": null} — do NOT invent, infer, or upgrade a vague intention into a commitment. A candidate who isn't ready to commit is data, not a gap to fill.
- Stay close to the candidate's own words; paraphrase minimally.
- Exactly one commitment: if several were stated, pick the most concrete and most recent.
- Each field at most 300 characters.
- The synthesis JSON may mention next steps the coach proposed — those do NOT count unless the candidate adopted one in their own words."""


def upgrade() -> None:
    op.create_table(
        "coach_commitments",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "coach_session_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("coach_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("context", sa.String(length=40), nullable=False),
        sa.Column("next_step", sa.Text(), nullable=False),
        sa.Column("due", sa.Text(), nullable=True),
        sa.Column("obstacle", sa.Text(), nullable=True),
        sa.Column("accountability", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False, server_default="open"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open','superseded','reviewed')",
            name="coach_commitments_status_check",
        ),
    )
    op.create_index(
        "ix_coach_commitments_account_context_status",
        "coach_commitments",
        ["account_id", "context", "status"],
    )
    op.create_index(
        "ix_coach_commitments_coach_session_id",
        "coach_commitments",
        ["coach_session_id"],
    )

    bind = op.get_bind()
    kind = "coach_commitment_extract"
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"), {"k": kind}
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version, model) "
                "VALUES (gen_random_uuid(), :k, :c, 1, :m) RETURNING id"
            ),
            {"k": kind, "c": _COACH_COMMITMENT_EXTRACT, "m": "claude-haiku-4-5-20251001"},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": kind, "c": _COACH_COMMITMENT_EXTRACT},
        )


def downgrade() -> None:
    op.execute("DELETE FROM prompt_template_versions WHERE kind = 'coach_commitment_extract'")
    op.execute("DELETE FROM prompt_templates WHERE kind = 'coach_commitment_extract'")
    op.drop_index(
        "ix_coach_commitments_coach_session_id", table_name="coach_commitments"
    )
    op.drop_index(
        "ix_coach_commitments_account_context_status", table_name="coach_commitments"
    )
    op.drop_table("coach_commitments")
