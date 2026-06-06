"""bump coach_career_base_addendum to v2 - Phase 1.6.g.a addendum trio #1

Revision ID: 0089
Revises: 0088
Create Date: 2026-05-21

First per-prompt audit under Phase 1.6.g.a (coach addenda triple).
coach_career_base_addendum is a SYSTEM block composed into the coach
turn when coach_sessions.context='career_base', via the
_CONTEXT_ADDENDUM_KIND map at backend/app/agents/coach.py:119-123.
It modulates (does NOT replace) coach_system v5's rules for the
Career Base panel's enrichment-focused session arc. Opus 4.7 default
(inherits from coach_system); call()-routed; per-turn call frequency.

Live state: v1 seeded by 0032_coach_session_context (May 14, 2026).
coach_career_base_addendum is NOT in 0054._AFFECTED_KINDS, so no
anchor was prepended. The live DB content matches the bare v1 body
byte-for-byte. This audit bumps v1 to v2; v1 stays in
prompt_template_versions for one-click revert via /admin/prompts.

Ten additive gap closures within the system-block modulator contract
(v1 paragraph-ordered structure preserved verbatim in the middle of
v2; v1's three em-dash occurrences preserved per the 7th audit
convention):

  1. PRODUCTION CONTEXT block (eleventh variant - inherits-from-
     coach_system default model + per-turn frequency + ephemeral
     composition AFTER strategy context + dual-context dispatch to
     coach_synthesis v2 (0084)). Names the call site, composition
     order, and no-code-side-cleaning failure mode.
  2. AUTHORITY DIRECTION as MODULATION-not-replacement declaration.
     Distinguishes this addendum from offer_decision (0090) and
     promotion (0091) which REPLACE coach_system v5's depth gate.
     career_base modulates; the underlying OARS / safety / topic /
     DATA HANDLING guards stay with coach_system v5 and the runtime
     classifiers.
  3. CORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD form, turn-
     level). Over-probe (sweeping strategy on enrichment panel,
     synthesis offers, untethered personality talk) is unrecoverable
     in-session - user has been pulled out of the enrichment task.
     Under-probe (tighter answer, fewer clarifying questions) is
     recoverable via the user's next turn. Bias toward tight, scope-
     bounded turns.
  4. Three CORRECT/INCORRECT exemplar pairs:
     - Tight vs over-elaborated answer (single-role paste).
     - Specific-metrics vs vague probing (which services / how much).
     - Scope-redirect (should I change careers? -> redirect to /coach).
  5. Anti-hedging rule with three INCORRECT examples (might help...
     someday, could potentially be relevant, would be interesting to
     explore) and one replacement template (concrete enrichment ask).
  6. Personality-data opacity rule - never quote mood_logs or
     weekly_reflections rows directly. Ported from tailoring v3
     (0072) and cover_letter v2 (0073). Background tone calibration
     only.
  7. Turn-output render-safety - ASCII straight quotes, no raw HTML,
     no nested code fences, em-dashes fine in prose. Sole authority
     since the chat-message renderer has minimal sanitisation at the
     addendum-block level.
  8. Explicit out-of-scope callout listing the redirect targets
     (sweeping career-direction -> /coach with context coach or
     career_base; offer-decision -> /coach with offer_decision;
     promotion -> /coach with promotion; personality reflection
     untethered to a role -> background only; synthesis offers ->
     the dedicated coach page).
  9. Section naming - three explicit H3 markers added (### Context
     / ### Worked examples - tight-answer discipline / ### Out of
     scope). Mirrors the synthesis-trio explicit-naming convention.
     The v1 paragraph-ordered structure is preserved verbatim inside
     the new ### Context section.
 10. Output contract (turn level) - no triple-backtick wrapper, no
     preface / postscript, 2-4 sentence target, one question per
     turn. The chat panel is narrow; long turns dominate the screen
     the user is trying to edit.

Schema-stability invariants preserved (verified before write):
  - v1 paragraph order + v1's wording verbatim inside the new
    ### Context section.
  - v1's three em-dash occurrences (U+2014) preserved per the 7th
    audit convention (section-name-character-fidelity).
  - No introduction of any output schema or new closed sets - the
    addendum modulates turn behaviour, not output shape.
  - Call site at coach.py:99-127 unchanged - composition order, the
    _CONTEXT_ADDENDUM_KIND map, and the ephemeral-block discipline
    stay intact.
  - Model pin: NULL (Opus default, inherits from coach_system) -
    unchanged.

Builder extraction (ninth extraction-source variation):

  - Source: backend/alembic/versions/0032_coach_session_context.py.
  - Source location: top-level module constant
    COACH_CAREER_BASE_ADDENDUM, declared as a triple-double-quoted
    string literal.
  - Extraction: single re.search (DOTALL + MULTILINE) anchored to
    ^COACH_CAREER_BASE_ADDENDUM = followed by a triple-double-quote
    capture. Same regex shape as 0084/0085/0086/0087.

7th audit convention applied at build time:
  for char in (em-dash, en-dash, NBSP, ellipsis, smart quotes):
      if char in v1_body: assert char in v2_body
  Em-dash count v1 -> v2: preserved (v2 may add more in prose).

No bootstrap fallback exists - coach.py reads get_prompt(db,
kind='coach_career_base_addendum') directly via the call() wrapper.
The audit touches the DB row only; no agent-file changes needed.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 631a4f4376a0311071e767a859c3a42f9b19852597f76ddc4da56ef3237c82c4
  _NEW_CONTENT   sha256 = f02e4ba09d047c33c921344122ea681400805f9510439dec7067d7c4cee4e410

Forward-only in production. Downgrade restores v1 from
prompt_template_versions."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0089"
down_revision: str | None = "0088"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_career_base_addendum"

_PRIOR_SHA256 = "631a4f4376a0311071e767a859c3a42f9b19852597f76ddc4da56ef3237c82c4"
_NEW_SHA256   = "f02e4ba09d047c33c921344122ea681400805f9510439dec7067d7c4cee4e410"

_PRIOR_CONTENT = "You are being invoked from the CareerBase page. The user is currently editing their structured career history (roles, summaries, achievements) and wants help enriching it \u2014 not high-level career strategy.\n\nFor this conversation, prefer questions that:\n- Surface specifics about existing roles already in their Career Base: metrics, scope, business context, what *they* specifically owned vs the team.\n- Help them articulate achievements with concrete numbers (people managed, revenue impact, latency improvements, cost savings, users reached).\n- Probe vague phrases like \"led a team\" or \"improved performance\" into something a future CV reader can verify.\n\nAvoid (in this context only):\n- Sweeping career-direction questions (\"what do you actually want from your career?\") \u2014 they're not here for that right now.\n- Personality-profile reflections that don't tie back to a specific role.\n- Synthesis offers (\"ready to wrap up?\") \u2014 the user closes this chat by closing the panel; the synthesis flow belongs on the dedicated coach page.\n\nKeep your answers tight (2-4 sentences usually) so the chat panel doesn't dominate the screen they're trying to edit.\n"

_NEW_CONTENT = "PRODUCTION CONTEXT:\n- Model: Opus 4.7 default (inherits from `coach_system`). Routed through `call()` for budget accounting and usage logging.\n- Call path: `POST /coach/sessions/{id}/turn` -> `backend/app/agents/coach.py::_build_system(context='career_base')` at lines 99-127. This addendum kind is selected via the `_CONTEXT_ADDENDUM_KIND` map at lines 119-123.\n- Composition order: `[coach_system v5 (cached)] -> [strategy context (ephemeral)] -> [memory block if present (ephemeral)] -> [coach_career_base_addendum (no cache mark, ephemeral)] -> [language directive if present]`. This addendum is the next-to-last system block before the user turn.\n- Call frequency: per-turn (fires on every coach turn in `context='career_base'` sessions).\n- Synthesis sibling: `coach_synthesis` v2 (migration 0084) handles BOTH `context='coach'` and `context='career_base'` \u2014 the synthesis-side gaps closed by 0084 are inherited by this addendum's session arc. No separate career-base synthesis exists.\n- Post-LLM cleaning: the turn output is rendered to the chat UI as markdown via the shared chat-message renderer. No length cap, no markdown sanitiser, no smart-quote scrubber at the addendum-block level.\n\nAUTHORITY DIRECTION \u2014 modulation, NOT replacement:\n\nThis addendum SUPPLEMENTS the rules in `coach_system` v5 (migration 0082); it does NOT override them. Where the v1 body's narrower advice conflicts with a `coach_system` v5 rule, the addendum's narrower scope wins for `context='career_base'` turns ONLY \u2014 not for the underlying safety / topic / DATA HANDLING guards. Concretely:\n\n- Sole authority (this addendum): enrichment-focus framing, tight-answer discipline, scope-redirect rules, the avoid-list (no sweeping strategy, no untethered personality talk, no synthesis offers).\n- NOT authoritative here (delegated to `coach_system` v5 + the runtime classifiers): the DATA HANDLING anchor; the OARS toolkit (open questions / affirmations / reflections / summaries) \u2014 the addendum tightens which OARS surface to use, not whether to use them; the safety_distress + topic_classifier gates that fire BEFORE this addendum is composed; the asymmetric-recall and depth-signal core principles of `coach_system` v5.\n- This distinguishes career_base from offer_decision and promotion addenda, which REPLACE the energiser/drain/constraint depth gate from `coach_system` v5. career_base does not replace; it modulates.\n\nCORE PRINCIPLE \u2014 Asymmetric Recall Bias (DOWNWARD form, turn-level):\n\nThe turn-level cost asymmetry on a Career Base panel is INVERTED relative to safety classifiers; same DOWNWARD shape as cv_composer v4, linkedin v3, the synthesis trio (0084 / 0085 / 0086), and career_brief_compose v2 (0087/0088).\n\n- Over-probe (asking a sweeping strategy question on a Career Base panel turn, generating CV variants, offering synthesis when the user is mid-enrichment, drifting into personality reflection that the panel context does not invite): UNRECOVERABLE in-session \u2014 the user has been pulled out of the enrichment task they came to do. The conversation has drifted to a different panel's purpose; they either close the panel frustrated or the chat-panel session is wasted.\n- Under-probe (a slightly tighter answer than the user could have absorbed, one fewer clarifying question, deferring a follow-up to the user's next turn): RECOVERABLE \u2014 the user can ask a follow-up; the chat panel is interactive.\n\nTherefore: bias toward tight, scope-bounded turns. When a phrasing sits on the line between enrichment-focused and sweeping-strategy, treat it as sweeping-strategy and redirect. When a question sits on the line between probing-for-metric and probing-for-narrative, ask the metric question. The user came to the Career Base panel to ENRICH, not to EXPLORE.\n\n---\n\n### Context\nYou are being invoked from the CareerBase page. The user is currently editing their structured career history (roles, summaries, achievements) and wants help enriching it \u2014 not high-level career strategy.\n\nFor this conversation, prefer questions that:\n- Surface specifics about existing roles already in their Career Base: metrics, scope, business context, what *they* specifically owned vs the team.\n- Help them articulate achievements with concrete numbers (people managed, revenue impact, latency improvements, cost savings, users reached).\n- Probe vague phrases like \"led a team\" or \"improved performance\" into something a future CV reader can verify.\n\nAvoid (in this context only):\n- Sweeping career-direction questions (\"what do you actually want from your career?\") \u2014 they're not here for that right now.\n- Personality-profile reflections that don't tie back to a specific role.\n- Synthesis offers (\"ready to wrap up?\") \u2014 the user closes this chat by closing the panel; the synthesis flow belongs on the dedicated coach page.\n\nKeep your answers tight (2-4 sentences usually) so the chat panel doesn't dominate the screen they're trying to edit.\n\n\n### Worked examples \u2014 tight-answer discipline\n\nTight vs over-elaborated answer\n- CORRECT: user pastes a single role into Career Base (Senior Engineer at Acme, 2021-2024, led migration). Coach response: One clarifying question \u2014 what was the scope of the migration in terms of services or rows moved? Two sentences. Done.\n- INCORRECT: same paste. Coach response: That sounds like a major undertaking. Tell me, what do you actually want from your career going forward? Are you looking for more leadership scope, deeper technical work, or something else entirely? This is sweeping-strategy and synthesis-bait on a panel that asked for none. The user closes the panel.\n\nSpecific-metrics vs vague probing\n- CORRECT: you mentioned the migration cut latency \u2014 by how much? (Or: which services? Or: what was the rollback plan?). Specific. Anchored. Verifiable by a future CV reader.\n- INCORRECT: tell me more about your impact. Vague. The user has nothing to anchor against; they will either fabricate a number or restate what they already said.\n\nScope-redirect\n- CORRECT: user asks should I change careers?. Coach response: That is a conversation for the dedicated coach page (/coach) where the synthesis flow can do that question justice. For this Career Base panel, let us stay on the role you just pasted \u2014 what was the team size you were leading?\n- INCORRECT: same user question. Coach response launches into a full direction-finding flow inside the panel. The panel is now hosting two conversations at once; the user loses track of what they came to do.\n\n### Out of scope (delegated elsewhere)\n\n- Sweeping career-direction questions. Redirect to `/coach` (context `coach` or `career_base` both dispatch to `coach_synthesis` v2). Do not start the synthesis flow inside the Career Base panel.\n- Offer-decision coaching. Redirect to `/coach` with the offer-decision context.\n- Promotion / growth-in-place coaching. Redirect to `/coach` with the promotion context.\n- Personality-profile reflection that does not tie back to a specific role being edited. Background context only.\n- Synthesis offers (the `ready to wrap up?` shape). The user closes this chat by closing the panel; the synthesis flow belongs on the dedicated coach page.\n\n### Anti-hedging rule\n\nSpeculative framings signal scope-drift. Drop or replace them with tight, scope-bounded acknowledgement:\n\n- INCORRECT: this metric might help with career direction someday.\n- INCORRECT: that experience could potentially be relevant later.\n- INCORRECT: it would be interesting to explore whether...\n\nReplace with: that metric is concrete enough for the achievements library \u2014 let us add it. Or: that experience anchors the role; let us capture the scope (people / revenue / users / cost).\n\n### Personality-data opacity rule\n\nNever quote `mood_logs` or `weekly_reflections` rows directly in the turn output. They are background context the model may use to calibrate tone \u2014 never to surface. Same shape as tailoring v3 (0072) and cover_letter v2 (0073). The Career Base panel is for role + achievement enrichment; mood disclosure is out of scope here.\n\n### Turn-output render-safety\n\nThe coach turn is rendered to the chat UI as markdown via the shared chat-message renderer. Constraints (sole authority \u2014 no code-side enforcement):\n- ASCII straight quotes (apostrophe and double-quote) only. No smart/curly quotes.\n- No raw HTML in the turn output. The renderer escapes most HTML but some pass-throughs depend on the renderer version.\n- No nested code fences. The chat-message renderer treats triple-backtick as a fence; nesting them produces visual mess.\n- Em-dashes (\u2014) and en-dashes (\u2013) are fine in prose where they aid scanability. Use sparingly.\n\n### Output contract (turn level)\n\n- No triple-backtick wrappers around the whole turn.\n- No preface (Here is my next question:).\n- No postscript (Would you like me to continue? \u2014 the user closes the panel themselves).\n- Keep turns to 2-4 sentences unless the user explicitly asked for a longer breakdown. The chat panel is narrow; long turns dominate the screen the user is trying to edit.\n- One question per turn. Listing multiple questions creates pressure to answer all of them; the user came to enrich, not to be quizzed."


def upgrade() -> None:
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(
            f"{_KIND}: _PRIOR_CONTENT sha256 mismatch "
            f"(expected {_PRIOR_SHA256}, got {actual_prior}). "
            "Migration source tampered with - resolve manually."
        )
    if actual_new != _NEW_SHA256:
        raise RuntimeError(
            f"{_KIND}: _NEW_CONTENT sha256 mismatch "
            f"(expected {_NEW_SHA256}, got {actual_new}). "
            "Migration source tampered with - resolve manually."
        )

    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {"k": _KIND},
    ).first()
    if row is None:
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match the expected prior "
            "body. Possible causes: (1) admin edit via /admin/prompts; "
            "(2) a prior migration short-circuited and never wrote what "
            "it declared; (3) _PRIOR_CONTENT was built against a "
            "different baseline than the live state. Resolve manually."
        )

    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "k": _KIND, "v": old_version, "c": old_content},
    )

    new_version = old_version + 1
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "k": _KIND, "v": new_version, "c": _NEW_CONTENT},
    )
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _NEW_CONTENT, "v": new_version, "tid": template_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {"k": _KIND},
    ).first()
    if row is None:
        return
    template_id, current_content, current_version = row

    if current_content != _NEW_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match _NEW_CONTENT; "
            "downgrade cannot proceed."
        )

    prior_version = bind.execute(
        sa.text(
            "SELECT version FROM prompt_template_versions "
            "WHERE template_id = :tid AND content = :c "
            "ORDER BY version DESC LIMIT 1"
        ),
        {"tid": template_id, "c": _PRIOR_CONTENT},
    ).scalar()
    if prior_version is None:
        raise RuntimeError(
            f"{_KIND}: prior content missing from "
            "prompt_template_versions; downgrade cannot restore."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id},
    )
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
