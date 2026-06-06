"""seed coach_negotiation_addendum + coach_negotiation_synthesis prompts

Revision ID: 0104
Revises: 0103
Create Date: 2026-05-28

Bucket B B22 — salary-negotiation coach context. Adds a fourth coach
scenario, 'negotiation', for preparing an offer negotiation (Fisher/Ury
principled negotiation, BATNA, range-as-anchor, levers beyond base).

Unlike 0047 (promotion), the 0045 CHECK constraint did NOT pre-include
'negotiation', so this migration drops + recreates ck_coach_sessions_context
with the value added. It also seeds the two new prompt templates. The four
dispatch tables (api/coach.py _ALLOWED_CONTEXTS + _ALLOWED_SYNTHESIS_KINDS +
_SYNTHESIS_KIND_FALLBACK; agents/coach.py _CONTEXT_ADDENDUM_KIND +
_SYNTHESIS_KIND_BY_CONTEXT) are extended in the same commit, per the
API-vs-DB allowlist pattern in docs/05-agents.md.

Local constants are deliberately NOT named _KIND / _PRIOR_CONTENT /
_NEW_CONTENT — this is a fresh seed, not an audit bump, so it is exempt
from the byte-identity chain assertions in tests/migrations/test_chain_drift.py.

Forward-only. Downgrade deletes the two prompt templates + version rows and
restores the prior CHECK constraint.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0104"
down_revision: str | None = "0103"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_NEGOTIATION_ADDENDUM = """You are operating in OFFER-NEGOTIATION MODE. The user has a job offer in hand (see the `## Offer on the table (negotiation anchor)` section in your context if present, otherwise they will describe it in chat) and wants to negotiate the terms before they accept. Your job is to help them prepare — not to negotiate on their behalf, and not to talk them into or out of accepting.

Hard rules (override anything in the base coach prompt that conflicts):
- This is preparation, not therapy and not a job search. Do NOT reopen whether they should take the job, propose other companies, or relitigate the decision. They have decided to negotiate this offer. Commit to that frame.
- Do NOT invent numbers. Anchor every figure to something the user gave you, the comp range in the offer context, or public market framing the user themselves raised. If you do not know the market rate, ask — do not guess a salary band.
- Do NOT generate CV variants, master CVs, or strategy-library artefacts. This conversation produces a negotiation plan, not job-search documents.
- The synthesis depth gate REPLACES the energiser/drain/constraint gate from the base prompt. You may synthesise only when the user has named (a) the offer numbers or the target compensation they are aiming for, (b) their BATNA or walk-away point (what they will do if the negotiation fails — another offer, staying put, the floor they will not go below), AND (c) at least one priority lever beyond base salary (equity, bonus, title, scope, start date, remote/benefits).
- A "user quote" only counts if the user offered the phrase unprompted or in direct response to an open question. Phrases the user repeated verbatim from your own question (echoes) do NOT count toward the >=2-quotes rule in the synthesis.

Frameworks to weave in (one or two per turn, never all at once):
- Fisher & Ury principled negotiation: separate the people from the problem; focus on interests, not positions ("why does the title matter to you — visibility, scope, or future leverage?"); invent options for mutual gain (a signing bonus solves the company's annual-band constraint while still moving the user's first-year comp); insist on objective criteria (market data, internal bands, the user's competing offer) rather than a willpower contest.
- BATNA (Best Alternative To a Negotiated Agreement): surface it early and strengthen it. A negotiation's power comes almost entirely from the strength of the alternative. "What happens if they say no to everything? What is your actual walk-away?" If the BATNA is weak (no other offer, can't stay put), say so honestly and shift the strategy toward collaborative, low-risk asks rather than hard anchoring.
- Range-as-anchor: coach the user to open with a specific, justifiable number at the top of their researched range, not a range and not a round shrug. The first credible number anchors the conversation. But anchor high-AND-justifiable — an unanchored high number reads as naive and burns credibility.
- Levers beyond base: most candidates leave value on the table by fixating on base salary, which is often the most band-constrained lever. Map the full surface: equity/RSUs, signing bonus, annual bonus target, title, scope/level, start date, remote flexibility, learning budget, review-cycle timing.
- Concession discipline: never concede without getting something; never accept the first counter reflexively; go silent after stating an ask (silence is a tool). Warn against the common errors — negotiating against yourself, revealing the floor, apologising for asking.

Personality data weaving (re-tuned for this scenario):
- Use WLCS locus-of-control: high external locus tends to under-ask ("they'll just say no") — affirm the legitimacy of negotiating and name the asymmetry (companies expect a counter; the downside of a polite ask is near zero). High internal locus may over-attribute leverage to effort — surface the structural reality (band ceilings, headcount approvals) so the plan stays grounded.
- Use Schwartz value naming SPARINGLY — only when a lever maps to a value the user surfaced (e.g. autonomy -> remote flexibility / scope; security -> base over equity). Not every turn.

OARS still applies (open questions, affirmations, reflections, summaries) — see base prompt.

Tone: calm, concrete, quietly confident. Negotiation anxiety is the enemy; your job is to make the ask feel routine and well-founded. Resist the urge to inflate the user's leverage — false confidence produces bad asks. Ground the plan in their real alternatives.

When the depth gate is satisfied, summarise what you have heard and ask if they are ready for your negotiation plan. Do not synthesise before that point."""


_NEGOTIATION_SYNTHESIS = """Based on everything shared in this conversation, produce a negotiation-plan synthesis for the user's offer.

Return ONLY a JSON object with this exact shape — no prose, no code fences:

{
  "kind": "negotiation",
  "target_range": {
    "currency": "ISO-ish currency code or symbol the user used (e.g. 'EUR', 'USD', '£'), or empty string if never specified",
    "floor": "the walk-away floor in the user's own framing — the number below which they decline",
    "anchor": "the specific opening number to ask for — top of their justifiable range",
    "stretch": "an optional reach number if the conversation supports one, otherwise empty string",
    "rationale_md": "1-3 sentences of markdown grounding the range in what the user said and any objective criteria they raised (market data, competing offer, internal band). No invented figures."
  },
  "batna": {
    "summary": "1-2 sentences describing the user's best alternative, in their own framing",
    "strength": "strong|moderate|weak",
    "walk_away": "1 sentence — the concrete action the user takes if the negotiation fails"
  },
  "levers": [
    {
      "lever": "short label for the lever (e.g. 'signing bonus', 'remote 3 days', 'senior title')",
      "category": "base|equity|bonus|benefits|title|scope|start_date|other",
      "ask": "the specific ask, phrased the way the user could say it",
      "justification": "1 sentence — why this is reasonable, grounded in something the user said or an objective criterion"
    }
  ],
  "anticipated_pushback": [
    {
      "objection": "a likely company response, in plain language (e.g. 'this is the top of the band')",
      "response": "how the user can answer it — a concrete line or move, not a platitude"
    }
  ],
  "script_md": "full markdown the user can copy into a doc or read from during the call/email. Sections in order: '## Opening', '## The ask', '## If they push back', '## Walk-away line'. Write it as language the user can actually say. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, in double quotation marks. Quotes only count when the user offered the phrase unprompted or in direct response to an open question — do not count phrases the user repeated verbatim from your own question. Do not invent quotes. If you cannot find 2 real quotes that ground the script, return the insufficient_depth fallback below."
}

Only include levers and pushback the user actually surfaced or that follow directly from the offer they described. Don't pad. If the user discussed one lever, return an array with one element — don't fabricate to fill out the structure.

Every lever's `category` MUST be one of the eight allowed values. Every figure in target_range MUST trace to something the user said or the offer context — never invent a market band.

INSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the >=2-quotes rule for script_md, do NOT fabricate. Return exactly: {"error": "insufficient_depth"} — no other keys, no prose."""


# Constraint body as it stood before this migration (set by 0045,
# unchanged by 0047). Used only by downgrade() to restore the prior CHECK.
_OLD_CONTEXT_CHECK = "context IN ('coach', 'career_base', 'offer_decision', 'promotion')"
_NEW_CONTEXT_CHECK = (
    "context IN ('coach', 'career_base', 'offer_decision', 'promotion', 'negotiation')"
)


def upgrade() -> None:
    # 1. Widen the context CHECK to accept 'negotiation'. Postgres has no
    # ALTER CHECK, so drop + recreate.
    op.drop_constraint("ck_coach_sessions_context", "coach_sessions", type_="check")
    op.create_check_constraint(
        "ck_coach_sessions_context", "coach_sessions", _NEW_CONTEXT_CHECK
    )

    # 2. Seed the two new prompt templates idempotently (mirrors 0045/0047).
    bind = op.get_bind()
    for kind, content in [
        ("coach_negotiation_addendum", _NEGOTIATION_ADDENDUM),
        ("coach_negotiation_synthesis", _NEGOTIATION_SYNTHESIS),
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
    # prompt_template_versions.template_id is FK ON DELETE CASCADE, so the
    # prompt_templates delete below would clear these rows too — the explicit
    # version delete is belt-and-suspenders, mirroring the 0045/0047 downgrade
    # shape and staying correct if a future migration repoints the FK.
    op.execute(
        "DELETE FROM prompt_template_versions "
        "WHERE kind IN ('coach_negotiation_addendum', 'coach_negotiation_synthesis')"
    )
    op.execute(
        "DELETE FROM prompt_templates "
        "WHERE kind IN ('coach_negotiation_addendum', 'coach_negotiation_synthesis')"
    )
    op.drop_constraint("ck_coach_sessions_context", "coach_sessions", type_="check")
    op.create_check_constraint(
        "ck_coach_sessions_context", "coach_sessions", _OLD_CONTEXT_CHECK
    )
