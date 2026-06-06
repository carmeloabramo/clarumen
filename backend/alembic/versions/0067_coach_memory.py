"""add coach_memory table + seed coach_memory_compact prompt

Revision ID: 0067
Revises: 0066
Create Date: 2026-05-19

Session-to-session coach memory. Rolling LLM-distilled digest per
(account_id, context) folded in on each session close. Injected as a
new cached system block AFTER the strategy block (NOT inside it — the
strategy block is context-independent by contract; see the comment
inside `_strategy_context` from 2026-05-19 forbidding context-keyed
mutations).

Schema:
  - `coach_memory(id, account_id, context, digest_md,
    source_session_ids, token_estimate, created_at, updated_at)`.
    One row per (account_id, context) — UNIQUE composite index.
  - `context` is a String(40) matching `coach_sessions.context`
    values (coach / career_base / offer_decision / promotion).
    No CHECK constraint: the coach_sessions check (0045) already
    pins the allowed set; mirroring it here would force a coupled
    migration whenever a new context lands.
  - `source_session_ids` is a JSONB array of UUIDs already folded
    into the digest. Compaction is idempotent — skip if the closing
    session is already in this list.
  - `token_estimate` is an INTEGER recording the model's reported
    output tokens at last compaction. Used by the (future) admin
    panel + ops dashboards; not enforced at runtime.

Seeds `coach_memory_compact` prompt template at version 1 with
`model='claude-haiku-4-5-20251001'`. Compaction is cheap-summarisation,
not reasoning — Haiku is the right tier per the cost-routing table in
CLAUDE.md. Pinning the model in the seed (unlike 0065 → 0066 fix
where it landed NULL) avoids the same regression.

Forward-only. Downgrade drops the table + prompt rows.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_COACH_MEMORY_COMPACT = """You are maintaining the coach's rolling memory about a candidate across their coaching sessions. Your job: produce a concise, faithful digest the next coach turn can read in seconds.

You receive:
  - PRIOR DIGEST: the markdown digest from previous closed sessions (may be empty on first compaction).
  - NEW SESSION: the focus_notes + the user's own turns from the session that just closed + the synthesis JSONB if the user ran one.

Produce an updated digest in markdown, using EXACTLY these three H3 sections in this order. Omit a section ENTIRELY if you have no faithful content for it — do NOT write "none" or "n/a" placeholders.

### Stable themes
What recurs across sessions: the candidate's enduring drivers, constraints, value patterns, recurring tensions. 3-6 short bullets. Each bullet is grounded in something the candidate themselves said — paraphrase, but stay close to their words. If the prior digest already named a theme and the new session confirms it, keep it; if the new session contradicts it, replace it.

### Open threads
Questions the candidate is actively wrestling with that haven't resolved yet. 2-4 short bullets. Each names the question + the smallest concrete decision that would close it.

### Recent shifts
What changed in the most recent session vs. the prior digest. 1-3 short bullets. Could be: a new concrete commitment, a removed constraint, a direction the candidate ruled out, an emotional shift. Skip this section on first compaction (no prior to compare to).

GROUNDING RULES — strict:
- NEVER invent facts. Every bullet must trace to either the prior digest or the new session content.
- Quote sparingly — at most one verbatim quote per section. The digest is paraphrase, not transcript.
- If the prior digest contradicts the new session, the new session wins (the candidate's most recent words).
- No therapy language ("you are processing", "your inner narrative") — use direct career-coaching vocabulary.
- No personality-test jargon ("high Openness", "external WLCS") — those live in the strategy context already.
- Keep the entire digest under ~500 words. Brevity matters: this block is injected into every future coach turn.

OUTPUT FORMAT:
- Pure markdown. No HTML.
- No leading or trailing prose around the H3 sections.
- No # H1 — the digest is rendered inline under a "What the coach remembers" parent heading.

If the new session was too short or off-topic to extract anything useful, return the prior digest unchanged."""


def upgrade() -> None:
    op.create_table(
        "coach_memory",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("context", sa.String(length=40), nullable=False),
        sa.Column("digest_md", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "source_session_ids",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("token_estimate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "uq_coach_memory_account_context",
        "coach_memory",
        ["account_id", "context"],
        unique=True,
    )

    bind = op.get_bind()
    kind = "coach_memory_compact"
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"), {"k": kind}
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version, model) "
                "VALUES (gen_random_uuid(), :k, :c, 1, :m) RETURNING id"
            ),
            {"k": kind, "c": _COACH_MEMORY_COMPACT, "m": "claude-haiku-4-5-20251001"},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": kind, "c": _COACH_MEMORY_COMPACT},
        )


def downgrade() -> None:
    op.execute("DELETE FROM prompt_template_versions WHERE kind = 'coach_memory_compact'")
    op.execute("DELETE FROM prompt_templates WHERE kind = 'coach_memory_compact'")
    op.drop_index("uq_coach_memory_account_context", table_name="coach_memory")
    op.drop_table("coach_memory")
