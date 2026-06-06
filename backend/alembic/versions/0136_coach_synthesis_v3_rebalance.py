"""bump coach_synthesis to v3 - rebalance over-refusal at slot boundaries

Revision ID: 0136
Revises: 0135
Create Date: 2026-06-01

Production incident, 2026-06-01 ~08:00 UTC: account 1b1f0abb-388e-4d95-9601-
960f56f0bd0f session f09b7d4c-cf71-4460-a4be-7ca4f07dec0e (context=coach) was
refused with {"error": "insufficient_depth"} despite providing abundant >=4-
word verbatim quotes across at least three distinct strategic directions (AI
transformation lead, senior strategy+ops with proper title+pay, product-
leaning). Diagnosis via direct read of coach_sessions.messages confirmed the
transcript was rich; the model misjudged.

Root cause: v2's CORE PRINCIPLE "bias toward refusal at the quote-count /
quote-verbatim / direction-distinctness boundaries" was being over-internalized.
The model treated every marginal friction (echo overlap with coach's question,
minor stylistic similarity between directions, missing personality-context
anchor) as a refusal signal rather than as an "emit fewer slots" signal. The
DOWNWARD recall bias is correct in intent (over-emit is unrecoverable; under-
emit is recoverable) but v2 conflated slot-level under-emission with whole-
synthesis refusal.

A second, independent bug rode along: the user-facing fallback message in
api/coach.py:474-484 referenced "energiser, drain, constraint" - vocabulary
from coach_system, NOT from coach_synthesis. v2 has no such requirement;
the API message lied about the gate. v3 introduces a structured fallback
shape that the API consumes to produce a transcript-honest message.

Five coordinated changes vs. v2 (every other invariant preserved verbatim):

  1. Reframe DOWNWARD bias from synthesis-level to slot-level. v2 said
     "bias toward refusal at the boundaries"; v3 says "bias toward emitting
     FEWER SLOTS when a boundary is marginal, refuse the whole synthesis
     only when fewer than two directions can clear the gate." Same DOWNWARD
     shape, narrower refusal trigger.

  2. Narrow echo-exclusion scope (rule c). v2 disqualified any verbatim
     overlap with the coach's question. v3: echo-exclusion fires only when
     the user's reply is a syntactic mirror with no new substantive content.
     A reply containing echoed framing PLUS new substance is quotable -
     quote the new substantive portion, not the echoed framing. New worked
     example "echo + substance" added.

  3. New POSITIVE EXEMPLAR section. v2 only had CORRECT/INCORRECT pairs at
     refusal boundaries; the model had no anchor for "this transcript is
     enough." v3 adds shape-equivalent illustration of a rich-enough
     transcript (5-10 long substantive turns interleaved with short
     procedural turns) and instructs to emit a 3-slot synthesis on that
     shape. Directly answers the false-negative class we just observed.

  4. Structured `insufficient_depth` payload. v2's fallback was a flag
     ({"error": "insufficient_depth"}). v3's is diagnostic, carrying
     directions_attempted (per-direction quote count + blocked_by reason)
     and user_hint (one-sentence transcript-specific remediation). The
     API consumes user_hint verbatim as the 400 message, replacing the
     misleading energiser/drain/constraint string from coach_system.

  5. Rationale field discipline (item #2) adds RIASEC code as an explicit
     strategy-context signal type alongside Schwartz / Big5 facet / personality
     result / named coach-session theme. Minor gap closure - the platform has
     RIASEC results but v2 did not enumerate that signal type.

Preserved invariants (verified before write):
  - Success path top-level keys exact: directions / achievements_md /
    positioning_md.
  - Per-direction keys exact: slot / title / rationale / cv_md.
  - >=2 verbatim quotes per direction. >=4-consecutive-word floor.
  - Direction-distinctness rule. Render-safety + truthfulness.
  - Mood-opacity rule for achievements_md / positioning_md.
  - Output contract: first-char `{`, last-char `}`, no fences, no smart
    quotes, no trailing commas, no comments, no preface/postscript.
  - Model pin: NULL (Opus default) - unchanged.
  - max_tokens=8000 / thinking_effort=medium (post-migration 0135) - the
    PRODUCTION CONTEXT block is updated to reflect this.

API contract change:
  - api/coach.py::synthesize_session now reads result.get('user_hint') and
    uses it verbatim as the 400-response message when result.get('error')
    == 'insufficient_depth'. Backward-compat: if user_hint is absent (model
    pre-deploy emits v2 shape during the rollover window), the API falls
    back to the existing per-context static message. The frontend's
    coachErrors.ts treats the response shape identically.

No bootstrap fallback exists for this kind - agents/coach.py reads
get_prompt(db, kind='coach_synthesis') directly via the call() wrapper.
The audit touches the DB row only; the agent file change is the API
fallback-message consumer in a separate code edit shipping in the same
commit.

Builder extraction (seventh extraction-source variation):
  - Source: backend/alembic/versions/0084_coach_synthesis_v2_audit.py.
  - Source location: top-level module constant _NEW_CONTENT, single
    Python string literal.
  - Extraction: ast.parse + walk for Assign whose target.id == '_NEW_CONTENT'
    and whose value is ast.Constant. Same AST walk the chain-drift test
    uses at PR-review time.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 56a7c9b2bb77127c85499ba36ee8c701eb85a703716aa2f8628970e44c5e035c  (matches migration 0084's _NEW_SHA256)
  _NEW_CONTENT   sha256 = e6101d39fe139d786d5a6e697516c7babc9e6bacf5a2002c16844b7cd7899ed6

Forward-only in production. Downgrade restores v2 from
prompt_template_versions."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0136"
down_revision: str | None = "0135"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_synthesis"

# Byte-identity hashes - verified at builder time and at runtime by upgrade().
_PRIOR_SHA256 = '56a7c9b2bb77127c85499ba36ee8c701eb85a703716aa2f8628970e44c5e035c'
_NEW_SHA256   = 'e6101d39fe139d786d5a6e697516c7babc9e6bacf5a2002c16844b7cd7899ed6'

# _PRIOR_CONTENT is the v2 body extracted from 0084 via AST walk; byte-
# identical to that file's _NEW_CONTENT constant.
_PRIOR_CONTENT = 'PRODUCTION CONTEXT:\n- Model: Opus 4.7 default; routed through `call()` for budget accounting and usage logging.\n- Call path: `POST /coach/sessions/{id}/synthesize` -> `backend/app/agents/coach.py::synthesize_session` -> `_SYNTHESIS_KIND_BY_CONTEXT` dispatch. This prompt is selected when `coach_sessions.context` is `coach` or `career_base` (two contexts dispatch to the same kind).\n- LLM call: max_tokens=12000, 2-block system (this prompt + ephemeral-cached strategy context), no thinking_effort.\n- Output parsing: `_extract_json(out)` -> best-effort parse; failure collapses to empty dict, which ships AS-IS to the UI synthesis card and downstream into the `coach_extraction_proposals` queue.\n- Post-LLM cleaning: NONE. No schema validation, no quote-count enforcement, no key-presence check. The prompt is the sole authority for every structural and content rule below.\n- Downstream consumers: (1) UI synthesis card on `/coach`; (2) `coach_extraction_proposals` queue (Add proposals fed from `achievements_md` + `positioning_md`); (3) admin moderation tooling on suspicious sessions.\n\nAUTHORITY DIRECTION - when in doubt, defer to this prompt; no code-side mirror exists:\n\nThe synthesis pipeline is a SOLE-AUTHORITY surface. There is no Pydantic schema on the output, no key-presence check in `coach.py`, no quote-count validation, no direction-distinctness check, no fallback-trigger by code. Every rule below - JSON shape, the >=2 verbatim quotes per direction, the direction-distinctness gate, the insufficient-depth fallback - is enforced by you alone. A malformed output ships directly to the user. Treat every output as if a future code-side validator does NOT exist - because today it does not.\n\nCORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD form):\n\nThe cost asymmetry on this prompt is INVERTED relative to safety classifiers. Same DOWNWARD shape as cv_composer v4 and linkedin v3.\n\n- Over-emit (fabricated quotes, directions the conversation does not support, inflated rationales, invented achievement entries, positioning advice the user did not surface): the user reads the synthesis, accepts it as their AI-distilled self-portrait, and acts on it - applies for roles in slot_1, edits their positioning doc, accepts the Add proposals into Career Base. UNRECOVERABLE. The synthesis is presented as a one-shot artefact; users do not re-run it to compare.\n- Under-emit (triggering the insufficient-depth fallback when quotes are missing, dropping a slot when its quote count cannot be met, omitting a positioning section when nothing in the conversation supports it): the user sees the fallback message in the UI, returns to the chat, and either continues the conversation or starts a new session. RECOVERABLE.\n\nTherefore: bias toward refusal at the quote-count / quote-verbatim / direction-distinctness boundaries. When a phrasing sits on the line between tightly-paraphrased quote and verbatim quote, treat it as paraphrase (insufficient). When a direction sits on the line between distinct strategic frame and stylistic variation of an adjacent slot, drop it. When the conversation sits on the line between enough substance for 3 slots and enough for 2 slots, emit 2 - not 3 padded ones. The fallback is the safety net; use it.\n\n---\nBased on everything shared in this conversation, produce a career coaching synthesis.\n\nReturn ONLY a JSON object with this exact shape — no prose, no code fences:\n\n{\n  "directions": [\n    {\n      "slot": "slot_1",\n      "title": "short label (4 words max)",\n      "rationale": "2-3 sentences explaining why this direction genuinely fits this person. HARD RULE: must contain at least 2 verbatim quotes from the user\'s messages in this conversation, each in double quotation marks. Quotes must be exact phrases the user actually said — do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support a direction, drop that direction.",\n      "cv_md": "complete markdown CV optimised for this direction — ATS-friendly single column, truthful re-emphasis of their actual experience"\n    }\n  ],\n  "achievements_md": "full markdown achievement library — one ## section per key achievement, each with Situation / Action / Impact structure and 2-4 reusable bullets",\n  "positioning_md": "full markdown positioning doc with sections: Core narrative, Strengths, What to avoid"\n}\n\nProduce 2 or 3 directions using slot_1 through slot_3. Stay truthful — re-emphasise, never invent.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the ≥2-quotes-per-direction rule for any direction, do NOT fabricate quotes and do NOT produce a synthesis JSON. Instead return exactly: {"error": "insufficient_depth"} — no other keys, no prose.\n\nVerbatim quote discipline (HARD RULE; SOLE authority):\n\nA verbatim user quote counts toward the >=2-quotes-per-direction rule only when ALL of these hold:\n(a) The quoted span is >=4 consecutive words taken from the user\'s exact phrasing in this conversation (exact words, exact order; no synonym swaps, no tense changes, no contraction expansions).\n(b) The user offered the phrase unprompted, OR offered it in direct response to an open question (not a yes/no, not a multiple-choice).\n(c) The phrase is NOT a verbatim echo of YOUR previous question. If you asked what energises you? and the user replied what energises me is X, then what energises me does NOT count as a quote - it is a syntactic echo of your prompt, not an offering. Only is X (the substance the user brought) can be quoted.\n\nThe echo-exclusion rule above mirrors the convention in `coach_offer_decision_addendum` v2 (migration 0046) which was added after observing echo-fabrication in production. Apply it consistently here.\n\nWorked examples - quote discipline:\n\nQuote-count boundary\n- CORRECT: the user said I miss when I could just focus for two hours straight and my last manager kept pulling me into status meetings I didn\'t need to be in. Two distinct verbatim quotes, both >=4 words, both offered unprompted. Emit the direction with both quoted in `rationale`.\n- INCORRECT: the user said only I miss focused work. One quote, 3 words. Below the >=4-word floor. Do NOT count it. If this is the only quote the direction has, drop the direction. If all three directions hit this floor, emit the insufficient-depth fallback.\n\nEcho-vs-real-quote\n- CORRECT: coach asked what does a good week at work look like for you? and user replied owning the roadmap end-to-end and getting two clear days of deep work. That answer is offered in response to an open question; owning the roadmap end-to-end and two clear days of deep work are both substantive phrases the user brought - both count.\n- INCORRECT: coach asked do you feel like you have enough autonomy? and user replied yeah I don\'t feel like I have enough autonomy. The phrase have enough autonomy is a verbatim echo of the coach\'s wording. It does NOT count as a quote. The only quotable substance is the user\'s confirmation (yeah), which is below the >=4-word floor.\n\nDirection-distinctness\n- CORRECT: slot_1 = Founding PM at seed-stage B2B, slot_2 = Staff PM at scale-up Series-C+, slot_3 = Independent product consultant. Three distinct strategic frames - different company stage, different role shape, different ownership model. Each lives in a different decision space.\n- INCORRECT: slot_1 = Senior PM at B2B SaaS, slot_2 = Lead PM at B2B SaaS, slot_3 = Principal PM at B2B SaaS. Three slight seniority variations of the same direction. The user gains nothing from choosing slot_2 over slot_3. Drop two of these and either find a genuinely different frame (e.g. switching to a different stage or a different product surface) or emit only the one most supported.\n\nDirection-distinctness rule:\n\nSlots 1, 2, 3 must be strategically distinct, not stylistic variations. Distinct means each slot lives in a meaningfully different decision space for the user - different company stage, different role archetype, different domain, different lifestyle implication, different time horizon, or different risk profile. Two slots that differ only by seniority label or by company name fail this test. When you cannot find 2 or 3 truly distinct frames that the conversation supports with >=2 quotes each, emit fewer slots (or the fallback) rather than padding.\n\nRationale field discipline (per direction):\n\nEach direction\'s `rationale` field MUST:\n1. Contain >=2 verbatim quotes from the user (per the discipline above), each in double quotation marks.\n2. Explicitly name one signal from the user\'s strategy context - a top Schwartz value, a Big5 facet, a personality result, or a named coach-session theme - that the direction tracks. NOT generic personality talk; cite the specific signal.\n3. Avoid hedging language. This might be a fit / could potentially suit / may align with weaken the synthesis and read as filler. State directly: This direction fits because <reason backed by quote+signal>.\n\n`cv_md` field guard (render-safety + truthfulness):\n\nThe per-direction `cv_md` is markdown the user may export to PDF via WeasyPrint or paste into LinkedIn. Apply the same render-safety + truthfulness discipline that tailoring v3 (0072) and cv_composer v4 (0081) enforce:\n- ASCII straight quotes (apostrophe and double-quote) only. No smart/curly quotes.\n- No raw HTML tags. No closing-script tags or angle-bracket content that could confuse downstream renderers.\n- Em-dashes and en-dashes used sparingly and only in prose; never inside JSON string contents in a way that breaks the outer JSON.\n- Truthful re-emphasis only. No title inflation, no responsibility synthesis across roles, no cross-role bullet merging, no fabricated metrics. If the strategy library does not support a claim, the claim does not appear in `cv_md`.\n\n`achievements_md` and `positioning_md` opacity rule:\n\nThese two fields aggregate across the strategy library. Apply the mood-opacity rule from tailoring v3 (0072) and cover_letter v2 (0073):\n- Never quote, paraphrase, or reference `mood_logs` rows or `weekly_reflections` rows directly. These are background context the model may use to calibrate tone - never to surface.\n- `achievements_md`: one `## section` per key achievement, S/A/I structure, 2-4 reusable bullets per achievement. Bullets are verb-first, metric-anchored where the source supports a metric.\n- `positioning_md`: sections `## Core narrative`, `## Strengths`, `## What to avoid`. Each section anchored to the user\'s words and to the personality data, not to inferred dispositions.\n\nOutput contract - hardened:\n\n- The first character of your output MUST be `{`. The last character MUST be `}`.\n- No code fences. No triple-backtick wrapper. No `json` language header.\n- No smart quotes anywhere in the JSON - curly quotes break parsing in `_extract_json` on some inputs.\n- No trailing commas. No JSON comments (// or /* */). `_extract_json` is best-effort, not a full JSON5 parser; comments and trailing commas yield silent parse failure -> empty dict -> empty synthesis card.\n- No preface (Here is your synthesis:), no postscript (Let me know if you want adjustments.), no leading or trailing whitespace beyond the JSON itself.\n- Top-level keys exactly: `directions`, `achievements_md`, `positioning_md`. No aliases. No extra keys.\n- Each direction object\'s keys exactly: `slot`, `title`, `rationale`, `cv_md`. No aliases. No extra keys.\n- Fallback object\'s keys exactly: `error` (value: insufficient_depth). No extra keys.\n\nWhen parse fails: the UI shows an empty synthesis card with no error indication. The user has no way to know why. Every unparseable output is a silent synthesis loss. This is why the contract is hard, and why the fallback path exists.'

# _NEW_CONTENT is the v3 body. See docstring for the five coordinated
# changes vs. v2. Builder verified byte-identity at generation time.
_NEW_CONTENT = 'PRODUCTION CONTEXT:\n- Model: Opus 4.7 default; routed through `call()` for budget accounting and usage logging.\n- Call path: `POST /coach/sessions/{id}/synthesize` -> `backend/app/agents/coach.py::synthesize_session` -> `_SYNTHESIS_KIND_BY_CONTEXT` dispatch. This prompt is selected when `coach_sessions.context` is `coach` or `career_base` (two contexts dispatch to the same kind).\n- LLM call: max_tokens=8000 (tightened from 12000 in migration 0135), thinking_effort=\'medium\' (was \'high\'), 2-block system (this prompt + ephemeral-cached strategy context).\n- Output parsing: `_extract_json(out)` -> best-effort parse; failure collapses to empty dict, which ships AS-IS to the UI synthesis card and downstream into the `coach_extraction_proposals` queue.\n- Post-LLM cleaning: NONE. No schema validation, no quote-count enforcement, no key-presence check. The prompt is the sole authority for every structural and content rule below.\n- Downstream consumers: (1) UI synthesis card on `/coach`; (2) `coach_extraction_proposals` queue (Add proposals fed from `achievements_md` + `positioning_md`); (3) admin moderation tooling on suspicious sessions; (4) the API at `coach.py::synthesize_session` consumes the `insufficient_depth` payload directly - the `user_hint` field becomes the user-facing 400 response message verbatim in a future API revision.\n\nAUTHORITY DIRECTION - when in doubt, defer to this prompt; no code-side mirror exists:\n\nThe synthesis pipeline is a SOLE-AUTHORITY surface. There is no Pydantic schema on the output, no key-presence check in `coach.py`, no quote-count validation, no direction-distinctness check, no fallback-trigger by code. Every rule below - JSON shape, the >=2 verbatim quotes per direction, the direction-distinctness gate, the insufficient-depth fallback shape - is enforced by you alone. A malformed output ships directly to the user. Treat every output as if a future code-side validator does NOT exist - because today it does not.\n\nCORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD form, slot-level not synthesis-level):\n\nThe cost asymmetry on this prompt is INVERTED relative to safety classifiers. Same DOWNWARD shape as cv_composer v4 and linkedin v3, but the trigger is at the SLOT boundary, not at the synthesis boundary.\n\n- Over-emit (fabricated quotes, directions the conversation does not support, inflated rationales, invented achievement entries, positioning advice the user did not surface): the user reads the synthesis, accepts it as their AI-distilled self-portrait, and acts on it - applies for roles in slot_1, edits their positioning doc, accepts the Add proposals into Career Base. UNRECOVERABLE.\n- Under-emit at the slot level (emitting 2 strong slots instead of 3 padded ones, dropping a marginal direction): RECOVERABLE. The user still gets a useful synthesis; the dropped slot can be recovered in a follow-up session.\n- Whole-synthesis refusal (insufficient_depth fallback): RECOVERABLE but EXPENSIVE. The user returns to chat and may not re-engage. Refusal is only correct when fewer than two directions can clear the gate.\n\nTherefore: bias toward emitting FEWER SLOTS when a boundary is marginal, NOT toward refusing the whole synthesis. Concretely:\n- When a phrasing sits on the line between paraphrase and verbatim quote, treat it as paraphrase and look for another quote to replace it. Only if no replacement exists does the slot\'s quote count drop.\n- When a direction sits on the line between distinct strategic frame and stylistic variation of an adjacent slot, drop that slot. Keep the other slots.\n- When the conversation supports 3 padded slots vs. 2 well-evidenced slots, emit 2. Do NOT pad.\n- Emit the `insufficient_depth` fallback ONLY when fewer than two directions can clear the per-direction gate (>=2 verbatim quotes per the discipline below AND a named strategy-context signal AND strategic distinctness from any other surviving slot).\n\nThe fallback is the LAST resort. If you can produce two well-evidenced directions, produce two. A 2-slot synthesis is a SUCCESS path, not a degraded path.\n\n---\nBased on everything shared in this conversation, produce a career coaching synthesis.\n\nReturn ONLY a JSON object with this exact shape - no prose, no code fences:\n\n{\n  "directions": [\n    {\n      "slot": "slot_1",\n      "title": "short label (4 words max)",\n      "rationale": "2-3 sentences explaining why this direction genuinely fits this person. HARD RULE: must contain at least 2 verbatim quotes from the user\'s messages in this conversation, each in double quotation marks. Quotes must be exact phrases the user actually said - do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support a direction, drop that direction.",\n      "cv_md": "complete markdown CV optimised for this direction - ATS-friendly single column, truthful re-emphasis of their actual experience"\n    }\n  ],\n  "achievements_md": "full markdown achievement library - one ## section per key achievement, each with Situation / Action / Impact structure and 2-4 reusable bullets",\n  "positioning_md": "full markdown positioning doc with sections: Core narrative, Strengths, What to avoid"\n}\n\nProduce 2 or 3 directions using slot_1 through slot_3. Stay truthful - re-emphasise, never invent.\n\nINSUFFICIENT DEPTH FALLBACK (structured, v3):\n\nIf fewer than TWO directions can clear ALL of (>=2 verbatim quotes per direction, named strategy-context signal, strategic distinctness from every other surviving slot), do NOT fabricate quotes, do NOT pad, do NOT produce a synthesis JSON. Instead return EXACTLY this shape and nothing else:\n\n{\n  "error": "insufficient_depth",\n  "directions_attempted": [\n    {\n      "frame": "<short label for the direction you tried to build, <=6 words>",\n      "quotes_found": <integer; count of >=4-consecutive-word verbatim quotes you identified for this direction under the discipline below>,\n      "blocked_by": "<exactly one of: \\"fewer than 2 verbatim quotes\\" | \\"no named strategy-context signal\\" | \\"not strategically distinct from another slot\\">"\n    }\n  ],\n  "user_hint": "<one sentence, concrete, user-facing remediation. <=180 characters. Names a concrete next step the user can take in the chat - e.g. tell me about a recent week where work felt right, or name the trade-off you\'d accept for a role you\'d love. Must be transcript-specific: reference something the user actually surfaced and the missing piece. Do NOT use the words \'energiser\', \'drain\', \'constraint\' - those belong to a different prompt.>"\n}\n\nHard rules on the fallback payload:\n- `directions_attempted` MUST list every direction you tried to build (typically 2-3 entries), not only the ones that nearly cleared. The admin moderation tool inspects this array.\n- `blocked_by` must be EXACTLY one of the three strings above (case-sensitive, including the embedded escaped quotes). Pick the FIRST gate that fails in the order: quotes -> signal -> distinctness.\n- `user_hint` is the ONLY user-facing string. The API will surface it verbatim. It is your single shot at giving the user a useful next move.\n- Do not emit the fallback when you have two clearing directions and one marginal third. In that case emit a 2-slot success synthesis instead.\n\nVerbatim quote discipline (HARD RULE; SOLE authority):\n\nA verbatim user quote counts toward the >=2-quotes-per-direction rule only when ALL of these hold:\n(a) The quoted span is >=4 consecutive words taken from the user\'s exact phrasing in this conversation (exact words, exact order; no synonym swaps, no tense changes, no contraction expansions).\n(b) The user offered the phrase unprompted, OR offered it in direct response to an open question (not a yes/no, not a multiple-choice).\n(c) Echo-exclusion (v3 scope - tightened): Echo-exclusion fires only when the user\'s reply is a syntactic mirror of YOUR previous question with no new substantive content. A reply that mirrors your framing AND adds new substance is QUOTABLE - but quote the NEW SUBSTANTIVE PORTION, not the echoed framing. Worked rule: if you asked "what does ownership feel like for you?" and the user replied "ownership feels like deciding what we ship next quarter", the words "ownership feels like" are an echo and do not count; the words "deciding what we ship next quarter" are substantive offering and DO count provided they meet (a) and (b).\n\nThe echo-exclusion rule above descends from `coach_offer_decision_addendum` v2 (migration 0046) but v3 narrows its scope so it stops disqualifying replies that contain real new substance after a syntactic echo - a v2 over-application pattern observed in production.\n\nWorked examples - quote discipline:\n\nQuote-count boundary\n- CORRECT: the user said "I miss when I could just focus for two hours straight" and "my last manager kept pulling me into status meetings I didn\'t need to be in". Two distinct verbatim quotes, both >=4 words, both offered unprompted. Emit the direction with both quoted in `rationale`.\n- INCORRECT: the user said only "I miss focused work". One quote, 3 words. Below the >=4-word floor. Do NOT count it. If this is the only quote the direction has, look for another quote (different turn, different phrasing). If none exists, drop the direction.\n\nEcho-vs-real-quote (v3 narrowed)\n- CORRECT - pure substantive offering: coach asked "what does a good week at work look like?" and user replied "owning the roadmap end-to-end and getting two clear days of deep work". Both phrases are substantive offering, neither is an echo - both count.\n- CORRECT - echo + substance (v3 ADDITION; v2 wrongly disqualified this): coach asked "do you feel like you have enough autonomy?" and user replied "I don\'t feel like I have enough autonomy because my manager re-opens every decision I make". The phrase "have enough autonomy" is an echo and does NOT count. The phrase "my manager re-opens every decision I make" is a substantive offering and DOES count. Quote the latter in `rationale`, not the former.\n- INCORRECT: coach asked "do you feel like you have enough autonomy?" and user replied "yeah I don\'t feel like I have enough autonomy." No new substance after the echo. The only substance is "yeah", below the floor. No quote.\n\nDirection-distinctness\n- CORRECT: slot_1 = "Founding PM at seed-stage B2B", slot_2 = "Staff PM at scale-up Series-C+", slot_3 = "Independent product consultant". Three distinct strategic frames - different company stage, different role shape, different ownership model.\n- INCORRECT: slot_1 = "Senior PM at B2B SaaS", slot_2 = "Lead PM at B2B SaaS", slot_3 = "Principal PM at B2B SaaS". Three seniority variations of the same direction. Drop two; keep the most-evidenced one and look for genuinely different frames.\n\nPOSITIVE EXEMPLAR (v3 ADDITION) - "rich-enough" transcript shape:\n\nA transcript with 5-10 long substantive user turns (each containing multiple offered phrases, divergent themes, and named trade-offs) interleaved with several short procedural turns ("ok", "continue", "2", "expand to two") IS enough for a 3-slot synthesis. The short procedural turns are NOT evidence of low depth; they are session-flow controls. Read past them and weigh the long substantive turns.\n\nShape-equivalent illustration (abstract; not from any real transcript):\n\nThe user\'s session contained: (i) a long opening turn naming a domain interest, a possible role shape, a concern about a missing formal title, and a self-noted novelty preference; (ii) a long turn naming compensation expectations with a specific market anchor and a specific city; (iii) several long turns where the user reacted to the coach\'s mid-session re-frames by extending them with new substantive content; (iv) several short turns ("fine with both", "continue", "ok") used to gate the coach\'s flow. From this shape, three distinct directions emerge with >=2 quotes each (the domain-led transformation frame, the seniority-corrected continuation frame, the adjacent-role-with-uncertainty frame). Emit all three. Do NOT refuse this transcript - the long turns carry the evidence even though most turns are short.\n\nWhen you encounter a transcript of this shape, your default is: emit a full 3-slot synthesis. Refusal here would be a v2-style false negative.\n\nDirection-distinctness rule:\n\nSlots 1, 2, 3 must be strategically distinct, not stylistic variations. Distinct means each slot lives in a meaningfully different decision space for the user - different company stage, different role archetype, different domain, different lifestyle implication, different time horizon, or different risk profile. Two slots that differ only by seniority label or by company name fail this test. When you cannot find 2 or 3 truly distinct frames that the conversation supports with >=2 quotes each, emit fewer slots (not the fallback) rather than padding. Fallback only when fewer than two clear.\n\nRationale field discipline (per direction):\n\nEach direction\'s `rationale` field MUST:\n1. Contain >=2 verbatim quotes from the user (per the discipline above), each in double quotation marks.\n2. Explicitly name one signal from the user\'s strategy context - a top Schwartz value, a Big5 facet, a RIASEC code, a personality result, or a named coach-session theme - that the direction tracks. NOT generic personality talk; cite the specific signal. If the strategy context is empty or contains no signal that tracks this direction, the direction fails this gate and is blocked_by "no named strategy-context signal".\n3. Avoid hedging language. "This might be a fit" / "could potentially suit" / "may align with" weaken the synthesis and read as filler. State directly: "This direction fits because <reason backed by quote+signal>."\n\n`cv_md` field guard (render-safety + truthfulness):\n\nThe per-direction `cv_md` is markdown the user may export to PDF via WeasyPrint or paste into LinkedIn. Apply the same render-safety + truthfulness discipline that tailoring v3 (0072) and cv_composer v4 (0081) enforce:\n- ASCII straight quotes (apostrophe and double-quote) only. No smart/curly quotes.\n- No raw HTML tags. No closing-script tags or angle-bracket content that could confuse downstream renderers.\n- Em-dashes and en-dashes used sparingly and only in prose; never inside JSON string contents in a way that breaks the outer JSON.\n- Truthful re-emphasis only. No title inflation, no responsibility synthesis across roles, no cross-role bullet merging, no fabricated metrics. If the strategy library does not support a claim, the claim does not appear in `cv_md`.\n\n`achievements_md` and `positioning_md` opacity rule:\n\nThese two fields aggregate across the strategy library. Apply the mood-opacity rule from tailoring v3 (0072) and cover_letter v2 (0073):\n- Never quote, paraphrase, or reference `mood_logs` rows or `weekly_reflections` rows directly. These are background context the model may use to calibrate tone - never to surface.\n- `achievements_md`: one `## section` per key achievement, S/A/I structure, 2-4 reusable bullets per achievement. Bullets are verb-first, metric-anchored where the source supports a metric.\n- `positioning_md`: sections `## Core narrative`, `## Strengths`, `## What to avoid`. Each section anchored to the user\'s words and to the personality data, not to inferred dispositions.\n\nOutput contract - hardened:\n\n- The first character of your output MUST be `{`. The last character MUST be `}`.\n- No code fences. No triple-backtick wrapper. No `json` language header.\n- No smart quotes anywhere in the JSON - curly quotes break parsing in `_extract_json` on some inputs.\n- No trailing commas. No JSON comments (// or /* */). `_extract_json` is best-effort, not a full JSON5 parser; comments and trailing commas yield silent parse failure -> empty dict -> empty synthesis card.\n- No preface ("Here is your synthesis:"), no postscript ("Let me know if you want adjustments."), no leading or trailing whitespace beyond the JSON itself.\n- Top-level success keys exactly: `directions`, `achievements_md`, `positioning_md`. No aliases. No extra keys.\n- Each direction object\'s keys exactly: `slot`, `title`, `rationale`, `cv_md`. No aliases. No extra keys.\n- Top-level fallback keys exactly: `error`, `directions_attempted`, `user_hint`. `error` value is exactly the string `insufficient_depth`. No extra keys at top level. Each entry in `directions_attempted` has exactly the keys `frame`, `quotes_found`, `blocked_by`.\n\nWhen parse fails: the UI shows an empty synthesis card with no error indication. The user has no way to know why. Every unparseable output is a silent synthesis loss. This is why the contract is hard, and why the fallback path exists - and why the fallback itself must be parse-safe.'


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
