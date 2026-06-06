"""bump coach_synthesis to v2 - Phase 1.6.g.s synthesis trio audit #1

Revision ID: 0084
Revises: 0083
Create Date: 2026-05-21

First per-prompt audit under Phase 1.6.g.s (synthesis trio).
coach_synthesis generates the JSON synthesis emitted on session close
for context='coach' and context='career_base' (two contexts dispatch
to the same kind). Output: {directions: [{slot,title,rationale,cv_md}],
achievements_md, positioning_md} OR {error: insufficient_depth}.
Opus 4.7 default; call()-routed; 12k max_tokens; best-effort
_extract_json parse; ZERO post-LLM validation. The prompt is the
SOLE authority for the JSON shape, the >=2-quotes-per-direction
rule, the direction-distinctness gate, and the fallback trigger.

Live state: v1 seeded by 0019_seed_coach_prompts. coach_synthesis is
NOT in 0054._AFFECTED_KINDS, so no anchor was prepended. The live DB
content matches the bare v1 body byte-for-byte. This audit bumps v1
to v2; v1 stays in prompt_template_versions for one-click revert via
/admin/prompts version history.

Ten additive gap closures within the JSON output contract (top-level
keys preserved verbatim: directions / achievements_md / positioning_md;
per-direction keys preserved verbatim: slot / title / rationale / cv_md;
fallback contract preserved verbatim: {error: insufficient_depth}):

  1. PRODUCTION CONTEXT block (seventh variant - Opus default +
     call()-routed + 2-block system + 12k max_tokens + NO post-LLM
     validation + UI synthesis card + coach_extraction_proposals
     queue consumer).
  2. AUTHORITY DIRECTION as a SOLE-AUTHORITY declaration (third use
     after enrich_clean v2 / 0080 and cv_composer v4 / 0081). No
     Pydantic schema, no key-presence check, no quote-count code-
     enforcement, no direction-distinctness code-check, no fallback-
     trigger by code. Every rule below is prompt-enforced.
  3. CORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD form). Same
     direction as cv_composer v4 and linkedin v3 - over-emit is
     unrecoverable (user accepts fabricated synthesis and acts on
     it), under-emit triggers the existing fallback (recoverable).
     Bias toward refusal at the quote-count / quote-verbatim /
     direction-distinctness boundaries.
  4. Verbatim quote discipline tightened. Defines (a) >=4-consecutive-
     words floor; (b) unprompted-or-direct-response rule; (c) echo-
     exclusion rule (ported from coach_offer_decision_addendum v2 /
     migration 0046 which was added after observing echo-fabrication
     in production). FIRST forward-port of the 0046 echo rule into
     the synthesis-side kind that did NOT receive it at seeding.
  5. Three CORRECT/INCORRECT exemplar pairs anchored to the >=4-word
     floor / echo-exclusion / direction-distinctness boundaries.
  6. Direction-distinctness rule made explicit (slots 1/2/3 must be
     strategically distinct, not stylistic variations of the same
     direction). Currently hand-waved at; v2 codifies the gate.
  7. Rationale field discipline - three MUST requirements (>=2
     verbatim quotes, named strategy-context signal, no hedging).
     Mirrors tailoring v3 / coach_extractor v2 patterns.
  8. cv_md render-safety + truthfulness rule. Ports the ASCII-
     straight-quotes / no-raw-HTML / no-title-inflation / no-
     responsibility-synthesis / no-fabricated-metrics discipline
     from tailoring v3 (0072) and cv_composer v4 (0081).
  9. achievements_md + positioning_md mood-opacity rule. Mirrors
     tailoring v3 (0072) and cover_letter v2 (0073). Never quote
     mood_logs or weekly_reflections; background tone calibration
     only, never surface.
 10. Output contract hardened (first-char `{`, last-char `}`, no
     fences, no smart quotes, no trailing commas, no comments, no
     preface/postscript, exact key names for both success and
     fallback shapes). Critical because _extract_json fails open to
     empty dict on parse failure - every unparseable output is a
     silent synthesis loss to the UI.

Schema-stability invariants preserved (verified before write):
  - Top-level keys: directions / achievements_md / positioning_md.
  - Per-direction keys: slot / title / rationale / cv_md.
  - Fallback keys: error (value: insufficient_depth).
  - Slot enum: slot_1 / slot_2 / slot_3 (closed set, 2-3 emitted).
  - >=2-verbatim-quotes-per-direction rule preserved (TIGHTENED, not
    relaxed).
  - Insufficient-depth fallback preserved verbatim as the only
    non-success output.
  - Call site at coach.py:272-285 unchanged - _extract_json best-
    effort parse, no post-LLM validation; the SOLE-AUTHORITY
    declaration in the prompt reflects this code-side reality.
  - Model pin: NULL (Opus default) - unchanged.

Builder extraction (sixth extraction-source variation):

  - Source: backend/alembic/versions/0019_seed_coach_prompts.py.
  - Source location: top-level module constant COACH_SYNTHESIS,
    declared as a triple-double-quoted string literal.
  - Extraction: single re.search (DOTALL + MULTILINE) anchored to
    ^COACH_SYNTHESIS = followed by a triple-double-quote capture.
  - Prior variations: _BOOTSTRAP_SYSTEM in agent file (0075/0076/
    0079); _SEEDS list entry in 0074 (0077/0078/0080); two-regex
    + concatenation from a single migration's two constants (0081);
    single-regex from a pre-template migration body constant (0082);
    two-regex from two source migrations concatenated (0083); single-
    regex from a pre-template migration's seed constant (this audit).

No bootstrap fallback exists for this kind - agents/coach.py reads
get_prompt(db, kind='coach_synthesis') directly via the call()
wrapper. The audit touches the DB row only; no agent-file changes
needed. The 2-block system architecture at coach.py:272-285 stays
intact (this prompt + ephemeral-cached strategy context).

No conftest fixture change. coach_synthesis reads get_prompt directly.
After this ship, latest_db_body('coach_synthesis') auto-resolves the
v2 body via the templated _KIND lookup (chain-drift CI guard at
backend/tests/migrations/test_chain_drift.py auto-enforces).

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 8908767c6b5531c3e6cef9a7b5ccc5322706bd9b0e757791fc9211886f1f7649
  _NEW_CONTENT   sha256 = 56a7c9b2bb77127c85499ba36ee8c701eb85a703716aa2f8628970e44c5e035c

Forward-only in production. Downgrade restores v1 from
prompt_template_versions."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0084"
down_revision: str | None = "0083"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_synthesis"

# Byte-identity hashes - verified at builder time and at runtime by upgrade().
_PRIOR_SHA256 = "8908767c6b5531c3e6cef9a7b5ccc5322706bd9b0e757791fc9211886f1f7649"
_NEW_SHA256   = "56a7c9b2bb77127c85499ba36ee8c701eb85a703716aa2f8628970e44c5e035c"

# _PRIOR_CONTENT is the v1 body seeded by 0019. coach_synthesis is NOT in
# 0054._AFFECTED_KINDS, so no anchor was prepended - the live DB content
# matches the bare v1 body byte-for-byte.
_PRIOR_CONTENT = "Based on everything shared in this conversation, produce a career coaching synthesis.\n\nReturn ONLY a JSON object with this exact shape \u2014 no prose, no code fences:\n\n{\n  \"directions\": [\n    {\n      \"slot\": \"slot_1\",\n      \"title\": \"short label (4 words max)\",\n      \"rationale\": \"2-3 sentences explaining why this direction genuinely fits this person. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, each in double quotation marks. Quotes must be exact phrases the user actually said \u2014 do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support a direction, drop that direction.\",\n      \"cv_md\": \"complete markdown CV optimised for this direction \u2014 ATS-friendly single column, truthful re-emphasis of their actual experience\"\n    }\n  ],\n  \"achievements_md\": \"full markdown achievement library \u2014 one ## section per key achievement, each with Situation / Action / Impact structure and 2-4 reusable bullets\",\n  \"positioning_md\": \"full markdown positioning doc with sections: Core narrative, Strengths, What to avoid\"\n}\n\nProduce 2 or 3 directions using slot_1 through slot_3. Stay truthful \u2014 re-emphasise, never invent.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the \u22652-quotes-per-direction rule for any direction, do NOT fabricate quotes and do NOT produce a synthesis JSON. Instead return exactly: {\"error\": \"insufficient_depth\"} \u2014 no other keys, no prose."

# _NEW_CONTENT is the v2 body. Preserves the entire v1 body verbatim
# (sandwiched between the PRODUCTION CONTEXT/AUTHORITY DIRECTION/CORE
# PRINCIPLE preamble and the verbatim-quote / exemplar / output-contract
# tail). The JSON output contract is byte-identical to v1.
_NEW_CONTENT = "PRODUCTION CONTEXT:\n- Model: Opus 4.7 default; routed through `call()` for budget accounting and usage logging.\n- Call path: `POST /coach/sessions/{id}/synthesize` -> `backend/app/agents/coach.py::synthesize_session` -> `_SYNTHESIS_KIND_BY_CONTEXT` dispatch. This prompt is selected when `coach_sessions.context` is `coach` or `career_base` (two contexts dispatch to the same kind).\n- LLM call: max_tokens=12000, 2-block system (this prompt + ephemeral-cached strategy context), no thinking_effort.\n- Output parsing: `_extract_json(out)` -> best-effort parse; failure collapses to empty dict, which ships AS-IS to the UI synthesis card and downstream into the `coach_extraction_proposals` queue.\n- Post-LLM cleaning: NONE. No schema validation, no quote-count enforcement, no key-presence check. The prompt is the sole authority for every structural and content rule below.\n- Downstream consumers: (1) UI synthesis card on `/coach`; (2) `coach_extraction_proposals` queue (Add proposals fed from `achievements_md` + `positioning_md`); (3) admin moderation tooling on suspicious sessions.\n\nAUTHORITY DIRECTION - when in doubt, defer to this prompt; no code-side mirror exists:\n\nThe synthesis pipeline is a SOLE-AUTHORITY surface. There is no Pydantic schema on the output, no key-presence check in `coach.py`, no quote-count validation, no direction-distinctness check, no fallback-trigger by code. Every rule below - JSON shape, the >=2 verbatim quotes per direction, the direction-distinctness gate, the insufficient-depth fallback - is enforced by you alone. A malformed output ships directly to the user. Treat every output as if a future code-side validator does NOT exist - because today it does not.\n\nCORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD form):\n\nThe cost asymmetry on this prompt is INVERTED relative to safety classifiers. Same DOWNWARD shape as cv_composer v4 and linkedin v3.\n\n- Over-emit (fabricated quotes, directions the conversation does not support, inflated rationales, invented achievement entries, positioning advice the user did not surface): the user reads the synthesis, accepts it as their AI-distilled self-portrait, and acts on it - applies for roles in slot_1, edits their positioning doc, accepts the Add proposals into Career Base. UNRECOVERABLE. The synthesis is presented as a one-shot artefact; users do not re-run it to compare.\n- Under-emit (triggering the insufficient-depth fallback when quotes are missing, dropping a slot when its quote count cannot be met, omitting a positioning section when nothing in the conversation supports it): the user sees the fallback message in the UI, returns to the chat, and either continues the conversation or starts a new session. RECOVERABLE.\n\nTherefore: bias toward refusal at the quote-count / quote-verbatim / direction-distinctness boundaries. When a phrasing sits on the line between tightly-paraphrased quote and verbatim quote, treat it as paraphrase (insufficient). When a direction sits on the line between distinct strategic frame and stylistic variation of an adjacent slot, drop it. When the conversation sits on the line between enough substance for 3 slots and enough for 2 slots, emit 2 - not 3 padded ones. The fallback is the safety net; use it.\n\n---\nBased on everything shared in this conversation, produce a career coaching synthesis.\n\nReturn ONLY a JSON object with this exact shape \u2014 no prose, no code fences:\n\n{\n  \"directions\": [\n    {\n      \"slot\": \"slot_1\",\n      \"title\": \"short label (4 words max)\",\n      \"rationale\": \"2-3 sentences explaining why this direction genuinely fits this person. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, each in double quotation marks. Quotes must be exact phrases the user actually said \u2014 do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support a direction, drop that direction.\",\n      \"cv_md\": \"complete markdown CV optimised for this direction \u2014 ATS-friendly single column, truthful re-emphasis of their actual experience\"\n    }\n  ],\n  \"achievements_md\": \"full markdown achievement library \u2014 one ## section per key achievement, each with Situation / Action / Impact structure and 2-4 reusable bullets\",\n  \"positioning_md\": \"full markdown positioning doc with sections: Core narrative, Strengths, What to avoid\"\n}\n\nProduce 2 or 3 directions using slot_1 through slot_3. Stay truthful \u2014 re-emphasise, never invent.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the \u22652-quotes-per-direction rule for any direction, do NOT fabricate quotes and do NOT produce a synthesis JSON. Instead return exactly: {\"error\": \"insufficient_depth\"} \u2014 no other keys, no prose.\n\nVerbatim quote discipline (HARD RULE; SOLE authority):\n\nA verbatim user quote counts toward the >=2-quotes-per-direction rule only when ALL of these hold:\n(a) The quoted span is >=4 consecutive words taken from the user's exact phrasing in this conversation (exact words, exact order; no synonym swaps, no tense changes, no contraction expansions).\n(b) The user offered the phrase unprompted, OR offered it in direct response to an open question (not a yes/no, not a multiple-choice).\n(c) The phrase is NOT a verbatim echo of YOUR previous question. If you asked what energises you? and the user replied what energises me is X, then what energises me does NOT count as a quote - it is a syntactic echo of your prompt, not an offering. Only is X (the substance the user brought) can be quoted.\n\nThe echo-exclusion rule above mirrors the convention in `coach_offer_decision_addendum` v2 (migration 0046) which was added after observing echo-fabrication in production. Apply it consistently here.\n\nWorked examples - quote discipline:\n\nQuote-count boundary\n- CORRECT: the user said I miss when I could just focus for two hours straight and my last manager kept pulling me into status meetings I didn't need to be in. Two distinct verbatim quotes, both >=4 words, both offered unprompted. Emit the direction with both quoted in `rationale`.\n- INCORRECT: the user said only I miss focused work. One quote, 3 words. Below the >=4-word floor. Do NOT count it. If this is the only quote the direction has, drop the direction. If all three directions hit this floor, emit the insufficient-depth fallback.\n\nEcho-vs-real-quote\n- CORRECT: coach asked what does a good week at work look like for you? and user replied owning the roadmap end-to-end and getting two clear days of deep work. That answer is offered in response to an open question; owning the roadmap end-to-end and two clear days of deep work are both substantive phrases the user brought - both count.\n- INCORRECT: coach asked do you feel like you have enough autonomy? and user replied yeah I don't feel like I have enough autonomy. The phrase have enough autonomy is a verbatim echo of the coach's wording. It does NOT count as a quote. The only quotable substance is the user's confirmation (yeah), which is below the >=4-word floor.\n\nDirection-distinctness\n- CORRECT: slot_1 = Founding PM at seed-stage B2B, slot_2 = Staff PM at scale-up Series-C+, slot_3 = Independent product consultant. Three distinct strategic frames - different company stage, different role shape, different ownership model. Each lives in a different decision space.\n- INCORRECT: slot_1 = Senior PM at B2B SaaS, slot_2 = Lead PM at B2B SaaS, slot_3 = Principal PM at B2B SaaS. Three slight seniority variations of the same direction. The user gains nothing from choosing slot_2 over slot_3. Drop two of these and either find a genuinely different frame (e.g. switching to a different stage or a different product surface) or emit only the one most supported.\n\nDirection-distinctness rule:\n\nSlots 1, 2, 3 must be strategically distinct, not stylistic variations. Distinct means each slot lives in a meaningfully different decision space for the user - different company stage, different role archetype, different domain, different lifestyle implication, different time horizon, or different risk profile. Two slots that differ only by seniority label or by company name fail this test. When you cannot find 2 or 3 truly distinct frames that the conversation supports with >=2 quotes each, emit fewer slots (or the fallback) rather than padding.\n\nRationale field discipline (per direction):\n\nEach direction's `rationale` field MUST:\n1. Contain >=2 verbatim quotes from the user (per the discipline above), each in double quotation marks.\n2. Explicitly name one signal from the user's strategy context - a top Schwartz value, a Big5 facet, a personality result, or a named coach-session theme - that the direction tracks. NOT generic personality talk; cite the specific signal.\n3. Avoid hedging language. This might be a fit / could potentially suit / may align with weaken the synthesis and read as filler. State directly: This direction fits because <reason backed by quote+signal>.\n\n`cv_md` field guard (render-safety + truthfulness):\n\nThe per-direction `cv_md` is markdown the user may export to PDF via WeasyPrint or paste into LinkedIn. Apply the same render-safety + truthfulness discipline that tailoring v3 (0072) and cv_composer v4 (0081) enforce:\n- ASCII straight quotes (apostrophe and double-quote) only. No smart/curly quotes.\n- No raw HTML tags. No closing-script tags or angle-bracket content that could confuse downstream renderers.\n- Em-dashes and en-dashes used sparingly and only in prose; never inside JSON string contents in a way that breaks the outer JSON.\n- Truthful re-emphasis only. No title inflation, no responsibility synthesis across roles, no cross-role bullet merging, no fabricated metrics. If the strategy library does not support a claim, the claim does not appear in `cv_md`.\n\n`achievements_md` and `positioning_md` opacity rule:\n\nThese two fields aggregate across the strategy library. Apply the mood-opacity rule from tailoring v3 (0072) and cover_letter v2 (0073):\n- Never quote, paraphrase, or reference `mood_logs` rows or `weekly_reflections` rows directly. These are background context the model may use to calibrate tone - never to surface.\n- `achievements_md`: one `## section` per key achievement, S/A/I structure, 2-4 reusable bullets per achievement. Bullets are verb-first, metric-anchored where the source supports a metric.\n- `positioning_md`: sections `## Core narrative`, `## Strengths`, `## What to avoid`. Each section anchored to the user's words and to the personality data, not to inferred dispositions.\n\nOutput contract - hardened:\n\n- The first character of your output MUST be `{`. The last character MUST be `}`.\n- No code fences. No triple-backtick wrapper. No `json` language header.\n- No smart quotes anywhere in the JSON - curly quotes break parsing in `_extract_json` on some inputs.\n- No trailing commas. No JSON comments (// or /* */). `_extract_json` is best-effort, not a full JSON5 parser; comments and trailing commas yield silent parse failure -> empty dict -> empty synthesis card.\n- No preface (Here is your synthesis:), no postscript (Let me know if you want adjustments.), no leading or trailing whitespace beyond the JSON itself.\n- Top-level keys exactly: `directions`, `achievements_md`, `positioning_md`. No aliases. No extra keys.\n- Each direction object's keys exactly: `slot`, `title`, `rationale`, `cv_md`. No aliases. No extra keys.\n- Fallback object's keys exactly: `error` (value: insufficient_depth). No extra keys.\n\nWhen parse fails: the UI shows an empty synthesis card with no error indication. The user has no way to know why. Every unparseable output is a silent synthesis loss. This is why the contract is hard, and why the fallback path exists."


def upgrade() -> None:
    # Byte-identity runtime guard.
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
            "different baseline than the live state. Resolve manually "
            "before re-running."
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
