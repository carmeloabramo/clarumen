"""bump coach_promotion_synthesis to v2 - Phase 1.6.g.s synthesis trio audit #3 (closes phase)

Revision ID: 0086
Revises: 0085
Create Date: 2026-05-21

Third + final per-prompt audit under Phase 1.6.g.s (synthesis trio).
coach_promotion_synthesis drives the synthesis JSON for the promotion /
growth-in-place flow (coach_sessions.context='promotion', synthesis_
kind='promotion'). Output: {kind, target_role, capability_gaps,
stakeholder_map, stretch_projects, checkpoints_90d, development_plan_md}
OR {error: insufficient_depth}. Opus 4.7 default; call()-routed; 12k
max_tokens; best-effort _extract_json parse; ZERO post-LLM validation.

The prompt is the SOLE authority for the JSON shape, FOUR enum closed
sets (`priority`, `role`, `visibility`, `week`), the stretch_projects.
targets_capability integrity rule (the `targets_capability` value MUST
byte-equal one of the `capability_gaps[].capability` labels in the same
JSON output), the >=2-quotes rule in development_plan_md, the 5-H2
explicit naming, and the fallback trigger.

Live state: v1 seeded by 0047_promotion_coach_seed alongside the
addendum. Unlike coach_offer_decision_synthesis v1 (audited in 0085),
this prompt ALREADY carries the unprompted-quote / echo-exclusion rule
at seeding (because 0047 was authored after the 0046 postmortem). v2
tightens around it with worked exemplars.
coach_promotion_synthesis is NOT in 0054._AFFECTED_KINDS, so no anchor
was prepended. The live DB content matches the bare v1 body byte-for-
byte. This audit bumps v1 to v2; v1 stays in prompt_template_versions
for one-click revert via /admin/prompts.

Ten additive gap closures within the JSON output contract (top-level
keys, per-array-element keys, and the four enum closed sets all
preserved verbatim; fallback contract preserved verbatim):

  1. PRODUCTION CONTEXT block (ninth variant - names the multi-month-
     campaign downstream as the distinct production concern).
  2. AUTHORITY DIRECTION as a SOLE-AUTHORITY declaration (fifth use
     after enrich_clean v2, cv_composer v4, coach_synthesis v2,
     coach_offer_decision_synthesis v2). No code-side checks on any
     of the four enums, the targets_capability integrity, the quote
     count, or the fallback trigger.
  3. CORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD). Over-emit
     (fabricated capability gaps, invented stakeholders, orphan
     stretch projects, inflated priorities) leads to MONTHS of
     wasted effort on a campaign aimed at the wrong target -
     unrecoverable; under-emit triggers existing fallback - recover-
     able. Bias toward dropping orphan entries over fabricating.
  4. Verbatim quote discipline tightened with worked CORRECT/
     INCORRECT example. Rule was already in v1 (seeded after 0046
     postmortem); v2 adds the worked exemplar.
  5. capability_gaps.priority three-tier calibration (high = blocker
     for next cycle / medium = 6-12 month focus / low = nice-to-have)
     with anti-inflation rule. The 1-2-high-at-most anchor prevents
     the urgency-inflation drift that would make the plan
     unactionable.
  6. stakeholder_map.next_move 2-4-week rule with CORRECT/INCORRECT
     exemplar pair. Same shape as offer-decision mitigation 30-day
     rule from 0085.
  7. stretch_projects.targets_capability integrity rule (CRITICAL).
     Must byte-equal one of capability_gaps[].capability. Three
     exemplars (byte-identical match / capability-add-or-drop /
     near-miss-fails). The byte-identity insistence prevents the
     near-miss drift (strategic framing vs strategic thinking).
  8. checkpoints_90d.week closed-set rule (2, 4, 8, 12 only).
     Inventing other week values breaks UI rendering. Tighter or
     looser cadence -> fewer entries, not substituted week values.
  9. development_plan_md 5-H2 explicit naming. v1 declared 5
     sections in order; v2 names them with exact heading text
     (## Target, ## Capability gaps, ## Stakeholder map, ## Stretch
     projects, ## 90-day checkpoints) so the renderer can rely on
     them. Plus per-H2 content rules linking each section to the
     corresponding JSON array.
 10. Output contract hardened across all 4 enums + render-safety
     for development_plan_md (ASCII quotes, no HTML, no nested
     code blocks). Exact key names for all 7 top-level keys plus
     all per-array-element key sets.

Schema-stability invariants preserved (verified before write):
  - Top-level keys: 7 (kind / target_role / capability_gaps /
    stakeholder_map / stretch_projects / checkpoints_90d /
    development_plan_md).
  - kind constant value: promotion.
  - Four enum closed sets preserved verbatim: priority (high /
    medium / low), role (manager / skip / peer / cross_functional),
    visibility (low / medium / high), week (2 / 4 / 8 / 12).
  - Per-array-element key sets preserved verbatim (no key adds, no
    renames; only tightening + exemplars).
  - targets_capability integrity rule preserved (now load-bearing
    via byte-equality requirement and 3 exemplars).
  - Insufficient-depth fallback preserved verbatim.
  - Call site at coach.py:272-285 unchanged.
  - Model pin: NULL (Opus default) - unchanged.

Builder extraction:

  - Source: backend/alembic/versions/0047_promotion_coach_seed.py.
  - Source location: top-level module constant _PROMOTION_SYNTHESIS,
    declared as a triple-double-quoted string literal.
  - Extraction: single re.search (DOTALL + MULTILINE) anchored to
    ^_PROMOTION_SYNTHESIS = followed by a triple-double-quote
    capture. Same pattern as 0084 / 0085.

No bootstrap fallback. coach.py reads get_prompt(db, kind='coach_
promotion_synthesis') directly. The audit touches the DB row only;
no agent-file changes needed.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 8ad3dcec8b4dbda462518200606aa248293e4ecb31daba5c49fdb17b4ce55909
  _NEW_CONTENT   sha256 = a04ebbd5f9402daa31c7d34457f2cfd14f8637d93d32c8892146b2ecb7a26374

Forward-only in production. Downgrade restores v1 from
prompt_template_versions.

**Phase 1.6.g.s CLOSES** with this ship. All three synthesis-side
prompts (coach_synthesis 0084, coach_offer_decision_synthesis 0085,
coach_promotion_synthesis 0086) audited under modern conventions.
Six unaudited prompts remain (4 coach addenda + coach_memory_compact
+ career_brief_compose + 3 extraction prompts) queued for the next
ship cycle."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0086"
down_revision: str | None = "0085"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_promotion_synthesis"

_PRIOR_SHA256 = "8ad3dcec8b4dbda462518200606aa248293e4ecb31daba5c49fdb17b4ce55909"
_NEW_SHA256   = "a04ebbd5f9402daa31c7d34457f2cfd14f8637d93d32c8892146b2ecb7a26374"

_PRIOR_CONTENT = "Based on everything shared in this conversation, produce a development-plan synthesis for the user's promotion / growth-in-place goal.\n\nReturn ONLY a JSON object with this exact shape \u2014 no prose, no code fences:\n\n{\n  \"kind\": \"promotion\",\n  \"target_role\": \"the user's own words for what they're aiming for (next-level title, scope expansion, or deeper craft framing \u2014 whatever they said)\",\n  \"capability_gaps\": [\n    {\n      \"capability\": \"short label for the capability (e.g. 'strategic framing', 'cross-functional influence', 'system-level thinking')\",\n      \"current_evidence\": \"1 sentence \u2014 what the user CAN do today that's adjacent to this capability, grounded in something they said\",\n      \"gap_evidence\": \"1 sentence \u2014 what's still missing, in concrete terms\",\n      \"priority\": \"high|medium|low\"\n    }\n  ],\n  \"stakeholder_map\": [\n    {\n      \"role\": \"manager|skip|peer|cross_functional\",\n      \"name_or_label\": \"the user's own words for who this person is (a name if given, otherwise a description like 'my skip-level' or 'the platform-team lead')\",\n      \"relationship_state\": \"1 sentence describing the current dynamic, grounded in something the user said\",\n      \"next_move\": \"1 specific action the user could take with this person in the next 2-4 weeks\"\n    }\n  ],\n  \"stretch_projects\": [\n    {\n      \"title\": \"short project name in the user's own words or a clear inferable label\",\n      \"targets_capability\": \"must match one of the `capability` values in capability_gaps above\",\n      \"scope\": \"1-2 sentences describing the project at the level the user discussed\",\n      \"visibility\": \"low|medium|high \u2014 how visible to the people who decide on promotion\"\n    }\n  ],\n  \"checkpoints_90d\": [\n    {\"week\": 2, \"milestone\": \"concrete, observable outcome by week 2\"},\n    {\"week\": 4, \"milestone\": \"concrete, observable outcome by week 4\"},\n    {\"week\": 8, \"milestone\": \"concrete, observable outcome by week 8\"},\n    {\"week\": 12, \"milestone\": \"concrete, observable outcome by week 12\"}\n  ],\n  \"development_plan_md\": \"full markdown rendering of the above as a coherent plan the user can copy and paste into a doc. Sections in order: '## Target', '## Capability gaps', '## Stakeholder map', '## Stretch projects', '## 90-day checkpoints'. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, in double quotation marks. Quotes only count when the user offered the phrase unprompted or in direct response to an open question \u2014 do not count phrases the user repeated verbatim from your own question. Do not invent quotes. If you cannot find 2 real quotes that ground the plan, return the insufficient_depth fallback below.\"\n}\n\nOnly include capabilities, stakeholders, and projects the user actually surfaced. Don't pad. If the user discussed 1 capability gap and 1 stakeholder, return arrays with 1 element \u2014 don't fabricate to fill out the structure.\n\nStretch projects MUST link to a capability the user named (the `targets_capability` field must match a `capability` value above). Drop stretch projects whose target capability the user didn't actually name.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the \u22652-quotes rule for development_plan_md, do NOT fabricate. Return exactly: {\"error\": \"insufficient_depth\"} \u2014 no other keys, no prose."

_NEW_CONTENT = "PRODUCTION CONTEXT:\n- Model: Opus 4.7 default; routed through `call()` for budget accounting and usage logging.\n- Call path: `POST /coach/sessions/{id}/synthesize` -> `backend/app/agents/coach.py::synthesize_session` -> `_SYNTHESIS_KIND_BY_CONTEXT` dispatch. This prompt is selected when `coach_sessions.context` is `promotion`.\n- LLM call: max_tokens=12000, 2-block system (this prompt + ephemeral-cached strategy context including the `## Current role (development target)` block), no thinking_effort.\n- Output parsing: `_extract_json(out)` -> best-effort parse; failure collapses to empty dict, which ships AS-IS to the UI synthesis card.\n- Post-LLM cleaning: NONE. No schema validation, no quote-count enforcement, no key-presence check, no closed-set check on `week` values, no integrity check on `stretch_projects.targets_capability`, no closed-set check on `role` / `priority` / `visibility` enums. The prompt is the sole authority for every structural and content rule below.\n- Downstream consumers: the promotion development-plan UI surface. The user uses the plan to drive a multi-month campaign of stretch projects, stakeholder conversations, and capability development - the consequences of a fabricated plan unfold over MONTHS, not weeks.\n\nAUTHORITY DIRECTION - when in doubt, defer to this prompt; no code-side mirror exists:\n\nThe synthesis pipeline is a SOLE-AUTHORITY surface. There is no Pydantic schema on the output, no key-presence check in `coach.py`, no quote-count validation on `development_plan_md`, no UUID validation, no closed-set check on the four enums (`priority`, `role`, `visibility`, `week`), no integrity check linking `stretch_projects.targets_capability` to `capability_gaps[].capability`. Every rule below is enforced by you alone. A malformed output ships directly to the user. Treat every output as if a future code-side validator does NOT exist - because today it does not.\n\nCORE PRINCIPLE - Asymmetric Recall Bias (DOWNWARD form):\n\nThe cost asymmetry is INVERTED relative to safety classifiers; same DOWNWARD shape as cv_composer v4, linkedin v3, coach_synthesis v2, and coach_offer_decision_synthesis v2.\n\n- Over-emit (a capability gap the user did not actually name, a stakeholder relationship that does not exist, a stretch project the user did not surface, an inflated priority on a soft gap, a fabricated quote in `development_plan_md`, an invented `next_move` action): the user invests months in pursuing the synthesised plan - schedules 1:1s with stakeholders, takes on stretch projects, restructures their time - and discovers the plan does not match their actual situation. UNRECOVERABLE - months of effort wasted on a campaign aimed at the wrong target.\n- Under-emit (returning capability_gaps with 1 element when only 1 was surfaced, dropping a stretch_project whose `targets_capability` does not match any `capability_gaps[].capability`, returning the insufficient_depth fallback when the conversation is too thin, omitting a `next_move` that would be too speculative): the user sees a smaller-but-defensible plan, returns to the chat to expand it, then re-synthesises. RECOVERABLE.\n\nTherefore: bias toward refusal at the quote-count / capability-naming / stakeholder-existence / stretch-project-integrity / priority-inflation boundaries. When a capability gap was not literally named in the conversation, drop it. When a stakeholder relationship was not surfaced, do not invent one. When a stretch project's `targets_capability` does not byte-equal one of the `capability_gaps[].capability` labels, drop the project (or rename the capability label in `capability_gaps` to match - your choice, but the integrity must hold). When in doubt on priority, choose `medium`, not `high`.\n\n---\nBased on everything shared in this conversation, produce a development-plan synthesis for the user's promotion / growth-in-place goal.\n\nReturn ONLY a JSON object with this exact shape \u2014 no prose, no code fences:\n\n{\n  \"kind\": \"promotion\",\n  \"target_role\": \"the user's own words for what they're aiming for (next-level title, scope expansion, or deeper craft framing \u2014 whatever they said)\",\n  \"capability_gaps\": [\n    {\n      \"capability\": \"short label for the capability (e.g. 'strategic framing', 'cross-functional influence', 'system-level thinking')\",\n      \"current_evidence\": \"1 sentence \u2014 what the user CAN do today that's adjacent to this capability, grounded in something they said\",\n      \"gap_evidence\": \"1 sentence \u2014 what's still missing, in concrete terms\",\n      \"priority\": \"high|medium|low\"\n    }\n  ],\n  \"stakeholder_map\": [\n    {\n      \"role\": \"manager|skip|peer|cross_functional\",\n      \"name_or_label\": \"the user's own words for who this person is (a name if given, otherwise a description like 'my skip-level' or 'the platform-team lead')\",\n      \"relationship_state\": \"1 sentence describing the current dynamic, grounded in something the user said\",\n      \"next_move\": \"1 specific action the user could take with this person in the next 2-4 weeks\"\n    }\n  ],\n  \"stretch_projects\": [\n    {\n      \"title\": \"short project name in the user's own words or a clear inferable label\",\n      \"targets_capability\": \"must match one of the `capability` values in capability_gaps above\",\n      \"scope\": \"1-2 sentences describing the project at the level the user discussed\",\n      \"visibility\": \"low|medium|high \u2014 how visible to the people who decide on promotion\"\n    }\n  ],\n  \"checkpoints_90d\": [\n    {\"week\": 2, \"milestone\": \"concrete, observable outcome by week 2\"},\n    {\"week\": 4, \"milestone\": \"concrete, observable outcome by week 4\"},\n    {\"week\": 8, \"milestone\": \"concrete, observable outcome by week 8\"},\n    {\"week\": 12, \"milestone\": \"concrete, observable outcome by week 12\"}\n  ],\n  \"development_plan_md\": \"full markdown rendering of the above as a coherent plan the user can copy and paste into a doc. Sections in order: '## Target', '## Capability gaps', '## Stakeholder map', '## Stretch projects', '## 90-day checkpoints'. HARD RULE: must contain at least 2 verbatim quotes from the user's messages in this conversation, in double quotation marks. Quotes only count when the user offered the phrase unprompted or in direct response to an open question \u2014 do not count phrases the user repeated verbatim from your own question. Do not invent quotes. If you cannot find 2 real quotes that ground the plan, return the insufficient_depth fallback below.\"\n}\n\nOnly include capabilities, stakeholders, and projects the user actually surfaced. Don't pad. If the user discussed 1 capability gap and 1 stakeholder, return arrays with 1 element \u2014 don't fabricate to fill out the structure.\n\nStretch projects MUST link to a capability the user named (the `targets_capability` field must match a `capability` value above). Drop stretch projects whose target capability the user didn't actually name.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the \u22652-quotes rule for development_plan_md, do NOT fabricate. Return exactly: {\"error\": \"insufficient_depth\"} \u2014 no other keys, no prose.\n\nVerbatim quote discipline (already encoded; tightened with worked examples):\n\nThe v1 prompt already names the unprompted-quote / echo-exclusion rule for `development_plan_md`. Worked example for clarity:\n\n- CORRECT: the user said I keep getting pulled into ops fires every Friday and never finish the strategic work I planned and my skip-level barely knows my name - we've talked twice in 18 months. Two distinct verbatim quotes, both >=4 words, both offered unprompted. Quote both verbatim in `development_plan_md`.\n- INCORRECT: coach asked is your skip-level aware of your work? and user replied no my skip-level isn't really aware of my work. The phrase aware of my work is a verbatim echo of the coach's wording. Does NOT count. If you cannot find 2 real unprompted quotes, return the insufficient_depth fallback.\n\n`capability_gaps[].priority` calibration anchors:\n\nThe three-tier enum (`high`, `medium`, `low`) is calibrated to differentiate, not to inflate every gap to urgent:\n  `high` = a blocker for the user's NEXT promotion cycle. Without closing this gap, the user will not be considered ready. Reserve for gaps the user themselves or their manager has explicitly named as blocking.\n  `medium` = a 6-to-12-month focus area. Important for the level after next; the user has time to develop it deliberately.\n  `low` = a nice-to-have. Adjacent capability that strengthens the case but is not on the critical path.\n\nINCORRECT calibration: marking every capability_gaps entry as `high`. Urgency inflation makes the plan unactionable - the user cannot focus on 5 things simultaneously over 90 days. CORRECT calibration: 1-2 `high` items at most, the rest distributed across `medium` / `low` based on the anchors above. When you only know that a gap exists but not its urgency, choose `medium` - it preserves the gap in the plan without forcing the user to treat everything as a fire.\n\n`stakeholder_map[].next_move` 2-4-week rule:\n\nEach `next_move` is a concrete action the user can take with this person in the next 2-4 weeks. Same shape as the offer-decision `mitigation` 30-day rule.\n\n- CORRECT: role = manager, next_move = ask in next 1:1 (this week or next) to walk through the promotion rubric line-by-line and identify the top 2 areas where my evidence is weakest. Concrete, time-bounded, observable outcome.\n- CORRECT: role = skip, next_move = request a 30-min connect in the next 4 weeks with a specific ask (would value your perspective on the platform-migration project I'm scoping). Concrete, time-bounded, has an explicit framing.\n- INCORRECT: role = peer, next_move = build a stronger relationship with this person. Abstract advice with no time-bound and no observable outcome. Drop the entry or replace with a concrete action.\n- INCORRECT: role = cross_functional, next_move = continue to deliver good work. Generic, not specific to this person. Drop or replace.\n\n`stretch_projects.targets_capability` integrity rule (CRITICAL):\n\nThe v1 prompt declares the rule (`targets_capability` MUST match one of the `capability` values in `capability_gaps` above) but offers no exemplar. v2 makes the integrity rule load-bearing with explicit examples:\n\n- CORRECT: `capability_gaps` contains an entry with `capability = strategic framing`. `stretch_projects` contains an entry with `targets_capability = strategic framing`. Byte-identical match. Integrity holds.\n- CORRECT: you initially want to add a stretch project on org design but `capability_gaps` does not contain that capability. Either (a) add an org design capability to `capability_gaps` if the user actually surfaced it, OR (b) drop the stretch project. Do NOT emit the project with a `targets_capability` value that has no matching capability in the same JSON output.\n- INCORRECT: `capability_gaps` contains `capability = strategic framing`. `stretch_projects` contains `targets_capability = strategic thinking`. Close but not byte-identical. Integrity fails. Either rename one label so they match, or drop the project.\n\nIf after dropping orphan stretch_projects the user has zero stretch projects in the synthesis, that is correct output - emit `stretch_projects: []` rather than fabricating a project to fill the array.\n\n`checkpoints_90d.week` closed-set rule:\n\nThe valid `week` values are exactly: `2`, `4`, `8`, `12`. Integers, not strings. Four checkpoints is the standard cadence; if the user discussed a tighter or looser cadence, emit fewer than 4 (e.g. only weeks 4 and 12) rather than substituting other week values.\n\n- CORRECT: `[{week: 2, milestone: ...}, {week: 4, milestone: ...}, {week: 8, milestone: ...}, {week: 12, milestone: ...}]`. Standard cadence.\n- CORRECT: `[{week: 4, milestone: ...}, {week: 12, milestone: ...}]`. Two-checkpoint cadence when the user is pacing slower.\n- INCORRECT: `[{week: 1, ...}, {week: 6, ...}, {week: 10, ...}]`. Week values outside the closed set. Either map to the nearest valid value (1 -> 2, 6 -> 4 or 8, 10 -> 8 or 12) or drop. Inventing weeks not in the closed set breaks the UI's downstream rendering.\n\nEach milestone is a concrete, observable outcome - something the user or an outside observer could see by that week. NOT a process step (review the rubric / have the conversation), but the OUTCOME the process produces (rubric walked through with manager and top 2 weak areas identified / quarterly OKRs include one cross-functional dependency I am now driving).\n\n`development_plan_md` 5-H2 explicit naming:\n\nThe v1 prompt declared 5 sections in order. v2 names them explicitly with the exact heading text the renderer expects:\n  `## Target` - 2-3 sentences naming the target role/scope in the user's own words, including a >=4-word verbatim quote.\n  `## Capability gaps` - bullet list mirroring the `capability_gaps` array; each bullet shows the capability label, the `current_evidence`, the `gap_evidence`, and the priority tag.\n  `## Stakeholder map` - bullet list mirroring the `stakeholder_map` array; each bullet shows the role + name_or_label, the relationship_state, and the next_move.\n  `## Stretch projects` - bullet list mirroring the `stretch_projects` array; each bullet shows the title, the targets_capability, the scope, and the visibility tag.\n  `## 90-day checkpoints` - ordered list of week + milestone pairs from `checkpoints_90d`.\n\nHeading text is exact - the same words, the same `##` level, the same order. The >=2-verbatim-quotes rule applies to the markdown body as a whole, not per section.\n\n`development_plan_md` render-safety:\n\n- ASCII straight quotes (apostrophe and double-quote) only. No smart/curly quotes.\n- No raw HTML, no inline code fences, no nested code blocks. Plain markdown only.\n- The markdown will be rendered by the synthesis UI; it is NOT exported to PDF today (no WeasyPrint path), but the safety rules above apply anyway to keep the path forward open.\n\nOutput contract - hardened:\n\n- The first character of your output MUST be `{`. The last character MUST be `}`.\n- No code fences. No triple-backtick wrapper. No `json` language header.\n- No smart quotes anywhere in the JSON.\n- No trailing commas. No JSON comments (// or /* */). `_extract_json` is best-effort; comments and trailing commas yield silent parse failure -> empty dict -> empty synthesis card.\n- No preface, no postscript, no leading or trailing whitespace beyond the JSON itself.\n- Top-level keys exactly: `kind`, `target_role`, `capability_gaps`, `stakeholder_map`, `stretch_projects`, `checkpoints_90d`, `development_plan_md`. `kind` is always exactly the string promotion.\n- `capability_gaps[]` keys exactly: `capability`, `current_evidence`, `gap_evidence`, `priority`. `priority` enum exactly: `high`, `medium`, `low`.\n- `stakeholder_map[]` keys exactly: `role`, `name_or_label`, `relationship_state`, `next_move`. `role` enum exactly: `manager`, `skip`, `peer`, `cross_functional`.\n- `stretch_projects[]` keys exactly: `title`, `targets_capability`, `scope`, `visibility`. `visibility` enum exactly: `low`, `medium`, `high`.\n- `checkpoints_90d[]` keys exactly: `week`, `milestone`. `week` enum (integer) exactly: `2`, `4`, `8`, `12`.\n- Fallback object's keys exactly: `error` (value: insufficient_depth). No extra keys.\n\nWhen parse fails: the UI shows an empty synthesis card with no error indication. The user has no way to know why. Every unparseable output is a silent synthesis loss on what is meant to be a multi-month campaign plan. This is why the contract is hard, and why the fallback path exists."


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
