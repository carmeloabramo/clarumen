"""bump coach_offer_decision_synthesis to v2 - Phase 1.6.g.s synthesis trio audit #2

Revision ID: 0085
Revises: 0084
Create Date: 2026-05-21

Second per-prompt audit under Phase 1.6.g.s (synthesis trio).
coach_offer_decision_synthesis drives the synthesis JSON for the offer-
decision flow (coach_sessions.context='offer_decision', synthesis_kind=
'offer_decision'). Output: {kind, value_fit_matrix, per_offer_risks,
premortem_narratives, due_diligence_questions, recommended_lean} OR
{error: insufficient_depth}. Opus 4.7 default; call()-routed; 12k
max_tokens; best-effort _extract_json parse; ZERO post-LLM validation.
The prompt is the SOLE authority for the JSON shape, the Schwartz
value enum, the 1-5 score calibration, the >=2-quotes rule in
recommended_lean, and the fallback trigger.

Live state: v1 seeded by 0045_coach_session_constraints alongside the
addendum (which was bumped to v2 in 0046 to add the unprompted-quote /
echo-exclusion rule after production echo-fabrication observations).
The synthesis half of the offer-decision pair (this prompt) did NOT
receive that rule at the time; v2 closes the gap.
coach_offer_decision_synthesis is NOT in 0054._AFFECTED_KINDS, so no
anchor was prepended. The live DB content matches the bare v1 body
byte-for-byte. This audit bumps v1 to v2; v1 stays in
prompt_template_versions for one-click revert via /admin/prompts.

Ten additive gap closures within the JSON output contract (top-level
keys and per-array-element keys preserved verbatim; fallback contract
preserved verbatim):

  1. PRODUCTION CONTEXT block - eighth variant, naming the offer-
     deadline time-pressure surface as a distinct production
     concern.
  2. AUTHORITY DIRECTION as a SOLE-AUTHORITY declaration (fourth use
     after enrich_clean v2, cv_composer v4, coach_synthesis v2).
     No Pydantic schema, no key check, no quote-count, no UUID
     validation, no Schwartz-enum check, no fallback-trigger by code.
  3. CORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD). Over-emit
     (fabricated lean / inflated scores / manufactured risks) under
     offer-deadline pressure is unrecoverable - user signs and
     declines other offers; under-emit triggers the existing
     insufficient_depth fallback or returns recommended_lean.job_id=
     null (recoverable - user returns to chat).
  4. Verbatim quote discipline ported from migration 0046 - >=4-word
     floor + unprompted-or-direct-response rule + echo-exclusion.
     CLOSES the original gap: 0046 added the rule to the addendum
     half of the offer-decision pair; this audit ports it to the
     synthesis half that never received it.
  5. CORRECT/INCORRECT exemplar pairs - quote-count boundary,
     Schwartz-value mapping, score calibration, risk-mitigation
     30-day rule.
  6. Schwartz value enum declared as a closed set (11 values incl.
     null). v1 prompt listed the enum but no anti-invention rule;
     v2 forbids inventing values outside the list and maps common
     user-language shorthands (learning/meaning/growth) to the
     correct enum value or to null.
  7. Score 1-5 calibration anchors. v1 prompt asked for 1-5 without
     defining the anchors; v2 anchors each integer to a specific
     evidence threshold (1 = active values conflict, 5 = strong
     alignment with >=2 concrete anchors). Score-inflation 3->4 to
     read more decisive is named as the DOWNWARD-bias violation
     this rule prevents.
  8. Per-offer risks + mitigation specificity rule. Risks must be
     concrete and offer-specific; mitigations must be 30-day-
     bounded actions, not abstract advice (build resilience etc.).
  9. Recommended-lean discipline tightened. Two-outcome explicit
     fork: either >=2 quotes -> set job_id + emit 2-3 sentences;
     or no quotes -> set job_id null + emit 1-sentence what's-
     missing message. Prefer null over fabrication.
 10. Output contract hardened (first-char `{`, last-char `}`, no
     fences, no smart quotes, no trailing commas, no comments, no
     preface/postscript, exact key names across all 6 top-level
     keys and all per-array-element key sets).

Schema-stability invariants preserved (verified before write):
  - Top-level keys: kind / value_fit_matrix / per_offer_risks /
    premortem_narratives / due_diligence_questions / recommended_lean.
  - kind constant value: offer_decision.
  - Per-array-element key sets preserved verbatim (no key adds, no
    renames; only tightening of rules and addition of exemplars).
  - Schwartz value enum preserved verbatim (now declared as closed
    set with anti-invention rule).
  - 1-5 score range preserved (now calibrated with anchors).
  - Insufficient-depth fallback preserved verbatim.
  - Call site at coach.py:272-285 unchanged.
  - Model pin: NULL (Opus default) - unchanged.

Builder extraction:

  - Source: backend/alembic/versions/0045_coach_session_constraints.py.
  - Source location: top-level module constant _OFFER_DECISION_
    SYNTHESIS, declared as a triple-double-quoted string literal.
  - Extraction: single re.search (DOTALL + MULTILINE) anchored to
    ^_OFFER_DECISION_SYNTHESIS = followed by a triple-double-quote
    capture. Same pattern as 0084.

No bootstrap fallback exists for this kind - coach.py reads
get_prompt(db, kind='coach_offer_decision_synthesis') directly. The
audit touches the DB row only; no agent-file changes needed.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 979837aed01d2c1c5ea194ea8df8d2e12e74e1d0843efc891a8fc7a35df322e6
  _NEW_CONTENT   sha256 = 2f07943daf0c77922bde5ee1da3725b47dab178540beb2df1674f7637bd9ee87

Forward-only in production. Downgrade restores v1 from
prompt_template_versions."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0085"
down_revision: str | None = "0084"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_offer_decision_synthesis"

_PRIOR_SHA256 = "979837aed01d2c1c5ea194ea8df8d2e12e74e1d0843efc891a8fc7a35df322e6"
_NEW_SHA256   = "2f07943daf0c77922bde5ee1da3725b47dab178540beb2df1674f7637bd9ee87"

_PRIOR_CONTENT = "Based on everything shared in this conversation, produce a decision-support synthesis for the user's job offers.\n\nReturn ONLY a JSON object with this exact shape \u2014 no prose, no code fences:\n\n{\n  \"kind\": \"offer_decision\",\n  \"value_fit_matrix\": [\n    {\n      \"criterion\": \"the user's own words for this decision criterion\",\n      \"schwartz_value\": \"self_direction|achievement|benevolence|conformity|hedonism|power|security|stimulation|tradition|universalism|null\",\n      \"offer_scores\": [\n        {\"job_id\": \"<uuid>\", \"score\": 1, \"rationale\": \"1 sentence grounded in evidence from the conversation or the offer context. score is 1-5.\"}\n      ]\n    }\n  ],\n  \"per_offer_risks\": [\n    {\"job_id\": \"<uuid>\", \"risks\": [{\"description\": \"...\", \"mitigation\": \"...\"}]}\n  ],\n  \"premortem_narratives\": [\n    {\"job_id\": \"<uuid>\", \"narrative\": \"imagine 18 months in and this offer went wrong: ...\"}\n  ],\n  \"due_diligence_questions\": [\n    {\"job_id\": \"<uuid>\", \"questions\": [\"specific question to ask the employer before deciding\"]}\n  ],\n  \"recommended_lean\": {\n    \"job_id\": \"<uuid>|null\",\n    \"rationale_md\": \"2-3 sentences. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, each in double quotation marks. Quotes must be exact phrases the user actually said \u2014 do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support a lean, return job_id null and explain in 1 sentence what's missing.\"\n  }\n}\n\nOnly include criteria the user explicitly named. Only score offers the user actually discussed in depth; if they only discussed one of two offers, leave the other's scores empty rather than fabricating.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the \u22652-quotes rule for the recommended_lean, do NOT fabricate. Return exactly: {\"error\": \"insufficient_depth\"} \u2014 no other keys, no prose."

_NEW_CONTENT = "PRODUCTION CONTEXT:\n- Model: Opus 4.7 default; routed through `call()` for budget accounting and usage logging.\n- Call path: `POST /coach/sessions/{id}/synthesize` -> `backend/app/agents/coach.py::synthesize_session` -> `_SYNTHESIS_KIND_BY_CONTEXT` dispatch. This prompt is selected when `coach_sessions.context` is `offer_decision`.\n- LLM call: max_tokens=12000, 2-block system (this prompt + ephemeral-cached strategy context including the `# Current job offers (decision context)` block), no thinking_effort.\n- Output parsing: `_extract_json(out)` -> best-effort parse; failure collapses to empty dict, which ships AS-IS to the UI synthesis card.\n- Post-LLM cleaning: NONE. No schema validation, no quote-count enforcement, no key-presence check, no UUID validation on `job_id` fields. The prompt is the sole authority for every structural and content rule below.\n- Downstream consumers: the offer-decision synthesis UI surface \u2014 value-fit matrix, per-offer risks, premortem narratives, due-diligence questions, recommended lean. The user reads this UNDER TIME PRESSURE (offers have deadlines) and acts on the recommended lean.\n\nAUTHORITY DIRECTION - when in doubt, defer to this prompt; no code-side mirror exists:\n\nThe synthesis pipeline is a SOLE-AUTHORITY surface. There is no Pydantic schema on the output, no key-presence check in `coach.py`, no quote-count validation on `recommended_lean.rationale_md`, no UUID validation on the `job_id` fields, no fallback-trigger by code, no closed-set check on `schwartz_value`. Every rule below is enforced by you alone. A malformed output ships directly to the user, who reads it under offer-deadline pressure. Treat every output as if a future code-side validator does NOT exist - because today it does not.\n\nCORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD form):\n\nThe cost asymmetry is INVERTED relative to safety classifiers; same DOWNWARD shape as cv_composer v4, linkedin v3, and coach_synthesis v2.\n\n- Over-emit (a fabricated value-fit score, a manufactured risk with vague mitigation, a `recommended_lean` with quotes the user did not actually say, a Schwartz value mapping that does not match the user's stated criterion): the user accepts the synthesis under time pressure, signs the offer the model recommended, and discovers the misalignment months later. UNRECOVERABLE - they have already declined the other offers.\n- Under-emit (returning `recommended_lean.job_id = null` when quotes are missing, omitting a criterion the user did not name explicitly, returning the insufficient_depth fallback when the conversation is too thin): the user sees the conservative output, returns to the chat for more depth, then re-synthesises. RECOVERABLE.\n\nTherefore: bias toward refusal at the quote-count / quote-verbatim / Schwartz-mapping / risk-specificity boundaries. When `recommended_lean` cannot be backed by 2 unprompted verbatim quotes, set `job_id` to null and use the 1-sentence explanation. When a criterion the user did not name explicitly comes to mind, do not invent it - drop the row. The user under time pressure benefits more from a smaller, defensible synthesis than from a confident-but-fabricated one.\n\n---\nBased on everything shared in this conversation, produce a decision-support synthesis for the user's job offers.\n\nReturn ONLY a JSON object with this exact shape \u2014 no prose, no code fences:\n\n{\n  \"kind\": \"offer_decision\",\n  \"value_fit_matrix\": [\n    {\n      \"criterion\": \"the user's own words for this decision criterion\",\n      \"schwartz_value\": \"self_direction|achievement|benevolence|conformity|hedonism|power|security|stimulation|tradition|universalism|null\",\n      \"offer_scores\": [\n        {\"job_id\": \"<uuid>\", \"score\": 1, \"rationale\": \"1 sentence grounded in evidence from the conversation or the offer context. score is 1-5.\"}\n      ]\n    }\n  ],\n  \"per_offer_risks\": [\n    {\"job_id\": \"<uuid>\", \"risks\": [{\"description\": \"...\", \"mitigation\": \"...\"}]}\n  ],\n  \"premortem_narratives\": [\n    {\"job_id\": \"<uuid>\", \"narrative\": \"imagine 18 months in and this offer went wrong: ...\"}\n  ],\n  \"due_diligence_questions\": [\n    {\"job_id\": \"<uuid>\", \"questions\": [\"specific question to ask the employer before deciding\"]}\n  ],\n  \"recommended_lean\": {\n    \"job_id\": \"<uuid>|null\",\n    \"rationale_md\": \"2-3 sentences. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, each in double quotation marks. Quotes must be exact phrases the user actually said \u2014 do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support a lean, return job_id null and explain in 1 sentence what's missing.\"\n  }\n}\n\nOnly include criteria the user explicitly named. Only score offers the user actually discussed in depth; if they only discussed one of two offers, leave the other's scores empty rather than fabricating.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the \u22652-quotes rule for the recommended_lean, do NOT fabricate. Return exactly: {\"error\": \"insufficient_depth\"} \u2014 no other keys, no prose.\n\nVerbatim quote discipline (HARD RULE; SOLE authority):\n\nA verbatim user quote counts toward the >=2-quotes-in-`recommended_lean.rationale_md` rule only when ALL of these hold:\n(a) The quoted span is >=4 consecutive words taken from the user's exact phrasing in this conversation.\n(b) The user offered the phrase unprompted, OR offered it in direct response to an open question.\n(c) The phrase is NOT a verbatim echo of YOUR previous question. If you asked which offer feels safer? and the user replied offer B feels safer, then feels safer does NOT count - it is a syntactic echo. The substantive content the user brought (offer B) is below the >=4-word floor on its own.\n\nThe echo-exclusion rule above mirrors the convention added to `coach_offer_decision_addendum` v2 in migration 0046 after observing echo-fabrication in production on this exact context. The synthesis half of the offer-decision pair (this prompt) did not receive the rule at that time; v2 closes the gap.\n\nWorked examples - quote discipline:\n\nQuote-count boundary\n- CORRECT: the user said the salary at offer A is enough to support my family without the equity pay-off and I'd be the only senior person on the platform team at offer B which terrifies me. Two distinct verbatim quotes, both >=4 words, both offered unprompted. Emit `recommended_lean` with both quoted in `rationale_md`.\n- INCORRECT: the user said offer A has better pay. 4 words exactly but echoed from the coach's earlier framing (do you feel offer A has better pay?). Echo, not quote. Do NOT count. If you cannot find 2 real quotes, return `recommended_lean.job_id = null` and use the 1-sentence explanation field.\n\nSchwartz value mapping\n- CORRECT: criterion = autonomy in how I structure my week (user's exact phrase), `schwartz_value = self_direction`. The criterion text is the user's literal framing; the value maps to it semantically (self_direction encompasses autonomy and self-determined goals).\n- INCORRECT: criterion = work-life balance (user's exact phrase), `schwartz_value = security`. Wrong mapping - work-life balance is a hedonism/benevolence/conformity blend depending on framing, not a security signal. When the mapping is ambiguous, use `null` rather than guess.\n\nScore calibration\n- CORRECT: criterion = chance to learn ML in production, offer_scores = [{job_id: A, score: 4, rationale: A's job description names a new ML platform initiative the user would join in month 2}, {job_id: B, score: 2, rationale: B is a mature data team with limited greenfield ML; user said it would be more about glue work}]. Scores are evidence-anchored to specific text from offer context or specific user phrases.\n- INCORRECT: criterion = compensation, offer_scores = [{job_id: A, score: 5, rationale: A pays more}, {job_id: B, score: 3, rationale: B pays less}]. Generic rationales. The 1-5 anchor tells you 5 = strong values alignment with concrete evidence; A pays more is the criterion restated, not evidence. If you don't have a specific comparison anchored to user words, use the lower score, not the higher one.\n\nRisk mitigation 30-day rule\n- CORRECT: risk = manager has only 6 months in role, may be early in their stabilisation curve. mitigation = ask the manager in week 1 to share what their first 90 days at the company looked like and what they would do differently. A concrete action the user can take in the next 30 days.\n- INCORRECT: risk = company growth may slow. mitigation = build resilience and stay adaptable. Abstract advice with no time-bounded action. If the only mitigation you can think of is abstract, the risk itself is probably too speculative - drop the row.\n\nSchwartz value enum (closed set):\n\n`schwartz_value` is constrained to exactly these literal string values, lowercase, snake_case where shown:\n  `self_direction`, `achievement`, `benevolence`, `conformity`, `hedonism`, `power`, `security`, `stimulation`, `tradition`, `universalism`, `null`\n\nUse `null` when the criterion does not map cleanly to any single value. NEVER invent a value outside this list. NEVER use `growth`, `autonomy`, `meaning`, `purpose`, `learning`, or any other shorthand - those are user-language criteria, not Schwartz values. Map them to the closed-set value below (e.g. learning -> self_direction; meaning -> universalism or benevolence depending on framing; growth -> achievement or self_direction depending on framing). When in doubt, prefer `null` over a forced mapping.\n\nScore 1-5 calibration anchors:\n\nEach integer in `offer_scores[].score` (1-5) has a calibrated meaning. The rationale must reflect the anchor:\n  1 = clear values conflict. The offer actively undermines this criterion (offer requires what the user does not want).\n  2 = mild misalignment. The offer does not support this criterion, but does not actively oppose it.\n  3 = neutral. Either insufficient evidence to score, OR the offer is consistent with the criterion without strong evidence either way.\n  4 = supports the criterion with at least one piece of concrete evidence (named in the offer's JD, named in the user's discussion of it, or named in a recruiter conversation the user reported).\n  5 = strong values alignment with multiple pieces of concrete evidence. Reserve for cases where you can cite >=2 specific anchors from the offer context.\n\nWhen evidence is missing, score 3, not 4. Inflating 3 -> 4 to make the synthesis read more decisive is the DOWNWARD-bias violation this rule exists to prevent.\n\nPer-offer risks specificity rule:\n\nEach `per_offer_risks[].risks[]` entry has two fields, both prompt-enforced (no code mirror):\n- `description`: a specific, concrete risk anchored to either the offer's JD/context or to something the user said about the offer. Generic risks (company may not succeed / role may change / team dynamics may shift) are NOT acceptable - they apply to every job.\n- `mitigation`: a concrete action the user can take in the next 30 days (week 1, week 2, before signing). Abstract advice (build resilience / stay adaptable / communicate openly) is NOT acceptable.\n\nPremortem narrative discipline:\n\nEach `premortem_narratives[].narrative` is 2-3 sentences answering: imagine 18 months in, this offer went wrong. What happened? Anchor to specific risks already named in `per_offer_risks` for the same `job_id`. The narrative should make the risks vivid by walking through the failure trajectory, not introduce new risks not mentioned elsewhere in the synthesis.\n\nDue-diligence questions discipline:\n\nEach `due_diligence_questions[].questions[]` entry is a specific question the user could ask the employer (hiring manager, skip-level, peer interview, recruiter follow-up) BEFORE signing. Each question maps to a risk or a criterion already named elsewhere in the synthesis. Generic questions (what's the team culture like? / what does success look like in this role?) are NOT acceptable - they extract no new information beyond what the user already has.\n\nRecommended lean discipline:\n\n`recommended_lean` is the highest-stakes field in this synthesis - the user reads it as the model's recommendation and acts on it under time pressure. Two outcomes:\n1. If you can find >=2 verbatim quotes (per the discipline above) supporting one offer over the other(s): set `job_id` to that offer's UUID and write 2-3 sentences in `rationale_md` containing both quotes verbatim. Do not name the loser offers in `rationale_md` - the lean is for; not against.\n2. If you cannot find >=2 verbatim quotes supporting any single offer: set `job_id` to `null` and write 1 sentence in `rationale_md` naming what's missing (e.g. The conversation has not yet surfaced enough of your concrete criteria to recommend a lean - return to the chat and name 2-3 things that would make one of these offers a yes for you).\n\nWhen `job_id` is null, the user sees a recoverable signal and returns to the chat. This is the intended behaviour - prefer null over a fabricated lean.\n\nOutput contract - hardened:\n\n- The first character of your output MUST be `{`. The last character MUST be `}`.\n- No code fences. No triple-backtick wrapper. No `json` language header.\n- No smart quotes anywhere in the JSON - curly quotes break parsing in `_extract_json` on some inputs.\n- No trailing commas. No JSON comments (// or /* */). `_extract_json` is best-effort, not a full JSON5 parser; comments and trailing commas yield silent parse failure -> empty dict -> empty synthesis card.\n- No preface (Here is your synthesis:), no postscript (Let me know if you want adjustments.), no leading or trailing whitespace beyond the JSON itself.\n- Top-level keys exactly: `kind`, `value_fit_matrix`, `per_offer_risks`, `premortem_narratives`, `due_diligence_questions`, `recommended_lean`. No aliases. No extra keys. `kind` is always exactly the string offer_decision.\n- `value_fit_matrix[]` keys exactly: `criterion`, `schwartz_value`, `offer_scores`. `offer_scores[]` keys exactly: `job_id`, `score`, `rationale`.\n- `per_offer_risks[]` keys exactly: `job_id`, `risks`. `risks[]` keys exactly: `description`, `mitigation`.\n- `premortem_narratives[]` keys exactly: `job_id`, `narrative`.\n- `due_diligence_questions[]` keys exactly: `job_id`, `questions` (where `questions` is a flat list of strings).\n- `recommended_lean` keys exactly: `job_id`, `rationale_md`.\n- Fallback object's keys exactly: `error` (value: insufficient_depth). No extra keys.\n\nWhen parse fails: the UI shows an empty synthesis card with no error indication, AT THE EXACT MOMENT THE USER IS DECIDING under offer-deadline pressure. Every unparseable output is a silent synthesis loss on a high-stakes surface. This is why the contract is hard, and why the fallback path exists."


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
