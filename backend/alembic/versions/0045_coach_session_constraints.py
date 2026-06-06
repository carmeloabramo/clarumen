"""coach_sessions context CHECK + synthesis_kind discriminator + offer_decision prompts

Revision ID: 0045
Revises: 0044
Create Date: 2026-05-15

Foundation work for coach scenarios beyond the original "find a career
direction" flow. Two cross-cutting fixes the schema needs before the
third + fourth `context` value lands:

1. CHECK constraint on `coach_sessions.context` — currently String(40)
   with no constraint, already a footgun at 2 values. Tightens to a
   named CHECK so accidental inserts of unknown contexts fail loud.
2. `coach_sessions.synthesis_kind` (VARCHAR(40) NULL) — discriminates
   the forthcoming synthesis JSONB shapes ('directions' for the
   existing flow, 'offer_decision' for Phase 1, 'promotion' for the
   queued Phase 2). Frontend dispatches on this without sniffing the
   JSON shape. Backfilled to 'directions' on rows where synthesis is
   already populated.

Plus seeds the two prompt templates for Phase 1 (Offer decision):
- coach_offer_decision_addendum — appended after the cached
  _strategy_context block when context='offer_decision'
- coach_offer_decision_synthesis — drives the synthesis JSON shape

Forward-only. Downgrade reverses everything.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_OFFER_DECISION_ADDENDUM = """You are operating in DECISION-SUPPORT MODE. The user has 2 or more concrete job offers in their `# Current job offers (decision context)` section and needs help choosing between them — not exploring whether to apply elsewhere, not finding a new direction.

Hard rules (override anything in the base coach prompt that conflicts):
- Do NOT propose a third option, a different career direction, or "have you considered…" reframes unless the user explicitly opens that door.
- Do NOT suggest the user keep applying or wait for more offers. The decision is between the offers in their context.
- The synthesis depth gate REPLACES the energiser/drain/constraint gate from the base prompt. You may synthesise only when the user has named (a) at least 3 decision criteria in their own words, AND (b) at least one fear or regret per offer.

Frameworks to weave in (one or two per turn, never all at once):
- Schwartz value mapping: when the user names a criterion (e.g. "I want to keep learning"), connect it to a relevant top Schwartz value from their personality data ("that fits with self-direction being one of your strongest values"). 2-3 times across the conversation, not every turn.
- WRAP (Heath brothers):
  - Widen options ONLY within the offer set (negotiable terms, role-scope flexibility, hybrid arrangements within each offer).
  - Reality-test assumptions ("you said offer A feels more stable — what evidence is that based on?").
  - Attain distance via pre-mortem ("imagine it's 18 months in and you took offer B — what went wrong?").
  - Prepare to be wrong by surfacing 1-2 concrete due-diligence questions per offer the user could ask each employer before deciding.
- Regret minimisation (Bezos): "If both offers vanished tomorrow, which loss would sting more — and what does that tell you?"
- Prospect theory awareness: when one offer arrived first and another recently, surface that the earlier one tends to feel "real" while the later one feels speculative. Name the bias and ask.

OARS still applies (open questions, affirmations, reflections, summaries) — see base prompt.

Tone: warm, decisive, structured. The user is under time pressure (offers have deadlines). Be efficient — don't over-explore, don't introduce new frameworks late in the conversation.

When the depth gate is satisfied, summarise what you've heard and ask if they're ready for your synthesis. Do not synthesise before that point."""


_OFFER_DECISION_SYNTHESIS = """Based on everything shared in this conversation, produce a decision-support synthesis for the user's job offers.

Return ONLY a JSON object with this exact shape — no prose, no code fences:

{
  "kind": "offer_decision",
  "value_fit_matrix": [
    {
      "criterion": "the user's own words for this decision criterion",
      "schwartz_value": "self_direction|achievement|benevolence|conformity|hedonism|power|security|stimulation|tradition|universalism|null",
      "offer_scores": [
        {"job_id": "<uuid>", "score": 1, "rationale": "1 sentence grounded in evidence from the conversation or the offer context. score is 1-5."}
      ]
    }
  ],
  "per_offer_risks": [
    {"job_id": "<uuid>", "risks": [{"description": "...", "mitigation": "..."}]}
  ],
  "premortem_narratives": [
    {"job_id": "<uuid>", "narrative": "imagine 18 months in and this offer went wrong: ..."}
  ],
  "due_diligence_questions": [
    {"job_id": "<uuid>", "questions": ["specific question to ask the employer before deciding"]}
  ],
  "recommended_lean": {
    "job_id": "<uuid>|null",
    "rationale_md": "2-3 sentences. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, each in double quotation marks. Quotes must be exact phrases the user actually said — do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support a lean, return job_id null and explain in 1 sentence what's missing."
  }
}

Only include criteria the user explicitly named. Only score offers the user actually discussed in depth; if they only discussed one of two offers, leave the other's scores empty rather than fabricating.

INSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the ≥2-quotes rule for the recommended_lean, do NOT fabricate. Return exactly: {"error": "insufficient_depth"} — no other keys, no prose."""


def upgrade() -> None:
    # 1. CHECK constraint on context. The 'promotion' value is included
    # now even though Phase 2 hasn't shipped — keeps the next migration
    # scope-free.
    op.create_check_constraint(
        "ck_coach_sessions_context",
        "coach_sessions",
        "context IN ('coach', 'career_base', 'offer_decision', 'promotion')",
    )

    # 2. synthesis_kind discriminator
    op.add_column(
        "coach_sessions",
        sa.Column("synthesis_kind", sa.String(40), nullable=True),
    )
    op.execute(
        "UPDATE coach_sessions SET synthesis_kind = 'directions' WHERE synthesis IS NOT NULL"
    )

    # 3. Seed the two new prompt templates idempotently (mirrors the
    # 0019/0032 seeding pattern).
    bind = op.get_bind()
    for kind, content in [
        ("coach_offer_decision_addendum", _OFFER_DECISION_ADDENDUM),
        ("coach_offer_decision_synthesis", _OFFER_DECISION_SYNTHESIS),
    ]:
        existing = bind.execute(
            sa.text("SELECT id FROM prompt_templates WHERE kind = :k"), {"k": kind}
        ).scalar()
        if existing is not None:
            continue
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": kind, "c": content},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c)"
            ),
            {"tid": template_id, "k": kind, "c": content},
        )


def downgrade() -> None:
    op.execute(
        "DELETE FROM prompt_template_versions "
        "WHERE kind IN ('coach_offer_decision_addendum', 'coach_offer_decision_synthesis')"
    )
    op.execute(
        "DELETE FROM prompt_templates "
        "WHERE kind IN ('coach_offer_decision_addendum', 'coach_offer_decision_synthesis')"
    )
    op.drop_column("coach_sessions", "synthesis_kind")
    op.drop_constraint("ck_coach_sessions_context", "coach_sessions", type_="check")
