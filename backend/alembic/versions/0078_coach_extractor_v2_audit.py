"""bump coach_extractor to v2 — Phase 1.6.f audit #4

Revision ID: 0078
Revises: 0077
Create Date: 2026-05-20

Fourth per-prompt audit on the six prompts seeded by migration 0074.
First audit on a Sonnet-pinned prompt. Templates the pattern for any
future Sonnet-class audit (career_brief_compose is the only other
Sonnet-pinned prompt today). The most-load-bearing extractor in the
codebase — 4 target surfaces, 3 intents, per-surface dominant-intent
rules, dedup discipline for achievements, 8-proposal cap, cooldown
semantics.

Symmetric-cost classifier. Asymmetric Recall Bias from safety_distress
v2 and topic_classifier v2 does NOT apply — over-emitting wastes one
review click per dropped proposal; under-emitting silently drops
legitimate updates. The user reviews per-item with Accept/Edit/Dismiss,
so calibration sits at the midpoint, not toward refusal. The audit
deliberately does NOT inherit the framing.

Ten additive gaps closed within the JSON output contract
(`{proposals: [{intent, target, target_id, target_index, value,
source_message_index, rationale}]}` preserved verbatim; call-site read
at coach_extractor.py:240-249 stays correctness-safe):

  1. Authority-direction declaration as a numbered 5-source cascade
     (most-fragmented split-authority case so far). The prompt body
     itself names the cascade as a mandatory constraint, not just the
     docstring.
  2. Per-surface CORRECT/INCORRECT exemplar pairs for all four
     surfaces (career_roles refine boundary, achievements add boundary,
     positioning_docs refine boundary, master_cvs refine-only boundary).
  3. Cooldown semantics surfaced — the 1-hour EDIT_COOLDOWN demotes
     refine/remove proposals to soft_suggestion=true. The model is now
     told to still emit them (the cooldown is display-only, not a
     content gate).
  4. 8-proposal cap urgency sharpened with explicit prioritisation
     order (high-confidence > speculative; metrics > vague; net-new >
     restate; refines-on-contradicted > additives) and "emit
     highest-signal FIRST".
  5. source_message_index semantics clarified against the `[N] role:`
     prefix in the conversation array; forbidden to cite assistant
     turns as proposal sources.
  6. Per-surface dominant-intent restated as a compact 4-row table at
     the top of the per-surface section (Sonnet handles tabular
     structure better than prose).
  7. Achievement dedup discipline tightened with three CORRECT
     exemplars (distinct-facet → add with dedup rationale; clearer-
     version → refine; restate-only → nothing) plus one INCORRECT
     exemplar (emit add for restate-only case).
  8. Rationale field discipline tightened to three explicit MUST
     requirements (signal citation, target+intent naming, no hedging).
     The achievement dedup rationale format preserved verbatim.
  9. Output contract hardened (first-char `{`, last-char `}`, no
     fences/smart-quotes/trailing-commas/comments/preface/postscript).
     Call site's existing strip-backticks + strip-json-header
     compensations are now unnecessary.
 10. Production-context paragraph naming the call path (POST
     /coach/sessions/{id}/extract), the Sonnet 4.6 pin rationale,
     the call() bypass rationale, the post-LLM authority gate, and
     the silent-drop-to-empty failure mode.

Schema-stability invariants preserved (verified before write):
  - Top-level shape `{"proposals": [...]}` unchanged.
  - Per-proposal keys (intent, target, target_id, target_index, value,
    source_message_index, rationale) unchanged.
  - Three-intent enum, four-target enum unchanged.
  - PROPOSAL SHAPE per-target sections preserved verbatim (load-bearing
    for the per-surface cleaners).
  - Dedup discipline section from the May 16 Tier 3 #3 audit preserved
    verbatim; v2 ADDS exemplars to the boundary, doesn't rewrite the
    rule.
  - Rules — CRITICAL preserved verbatim.

5-source authority cascade declared in the prompt body (the most-
fragmented split-authority case so far — confirms the cascade-
declaration pattern from the 7cbc2d5 convention scales):

  1. Intent allowlist {"add", "refine", "remove"} at
     coach_extractor.py:257 — authoritative.
  2. Target allowlist {"career_roles", "achievements",
     "positioning_docs", "master_cvs"} at coach_extractor.py:260 —
     authoritative.
  3. master_cvs refine-only guard at coach_extractor.py:263-264 —
     authoritative.
  4. 8-proposal cap (raw_proposals[:8]) at coach_extractor.py:253 —
     authoritative.
  5. Per-surface cleaners (_clean_role_proposal, _clean_achievement_
     proposal, _clean_positioning_proposal, _clean_master_cv_proposal,
     _validate_achievement_json) at coach_extractor.py:303+ —
     authoritative for per-field shapes / UUIDs / length caps / role
     membership.

Propagation rule: new constraints land in code FIRST, then the prompt.
The coach_extraction_proposals DB table is schema-permissive and NOT
authoritative — the agent-layer cleaners are the gate.

Builder extraction (preserves how _PRIOR_CONTENT was reconstructed
from the source migration, per the e7d181c convention):

  - Source file: backend/alembic/versions/0074_seed_six_hardcoded_prompts.py
  - Source location: the _SEEDS list entry where "kind": "coach_extractor"
  - Extraction: scan the source string for the literal `"kind": "coach_extractor"`,
    then find the next `"body": ` marker, then walk the JSON string
    literal with backslash-escape awareness (skip `\\` and `\"`,
    break on unescaped `"`), then json.loads the slice.
  - Same extraction pattern as 0077 (intent_classifier).

No bootstrap fallback exists for this kind — coach_extractor.py is
call()-routed (well, call()-bypassing — it uses the Anthropic client
directly with Sonnet 4.6 pinned) without a _BOOTSTRAP_SYSTEM constant.
The audit touches the DB row only; no agent-file changes needed. No
SEEDED/DIVERGENCE comment to apply.

No eval test file exists for coach_extractor today
(tests/evals/test_coach_extractor.py does not exist). The conftest
fixture from 6e587fe monkey-patches _resolve_system on safety +
topic_classifier; coach_extractor reads get_prompt directly, so
extending the fixture would need a different injection point. The
latest_db_body helper from the fixture already auto-resolves the v2
body for coach_extractor (verified standalone). Adding eval tests is
queued as a separate Phase 1.6.f infra ship.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 4e7531931b8e575ee4c4cd8303b4b67c54babc4c3b2a19b09ed5862d935990ee
  _NEW_CONTENT   sha256 = 6fe9bf399b332f74daefaf0698dfc64137a930f07b93b9909fd43114aa4f235b

Forward-only in production. Downgrade restores v1 from
prompt_template_versions; raises RuntimeError if the archive row is
missing.

Phase 1.6.f #4 closes with this ship. Two per-prompt audits remain
queued (role_summary_restructurer, enrich_clean) on behaviour-drift-
driven cadence."""
from collections.abc import Sequence
import hashlib

import sqlalchemy as sa
from alembic import op

revision: str = "0078"
down_revision: str | None = "0077"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_extractor"

# Byte-identity hashes — verified at builder time and at runtime by
# upgrade(). If either body is tampered with between builder write
# and migration apply, the runtime sha256 guard raises RuntimeError
# rather than mutating prompt_templates with corrupt content.
_PRIOR_SHA256 = "4e7531931b8e575ee4c4cd8303b4b67c54babc4c3b2a19b09ed5862d935990ee"
_NEW_SHA256   = "6fe9bf399b332f74daefaf0698dfc64137a930f07b93b9909fd43114aa4f235b"

# _PRIOR_CONTENT is byte-identical to the coach_extractor entry in
# migration 0074's _SEEDS list (the v1 seed). No bootstrap fallback
# exists for this kind — coach_extractor.py is call()-bypassing
# without a _BOOTSTRAP_SYSTEM constant; the only source of v1 truth
# is 0074's seed.
_PRIOR_CONTENT = "You are an extractor that reads a career-coaching conversation and proposes structured changes to the user's strategy library.\n\nYou see:\n1. The conversation between the user and the coach.\n2. The user's current career roles (id, title, company, summary, current bullet list).\n3. The user's current achievements (id, title, metric, role_id link).\n4. The user's current positioning doc, split into paragraphs.\n5. The user's current master CV slot configurations (slot_1 / slot_2 / slot_3, each with title, target_audience, selected role_ids, and achievement_ids_by_role).\n\nFor each item the user discussed, propose changes. Each proposal carries one of three intents \u2014 \"add\", \"refine\", \"remove\" \u2014 and one of four target surfaces \u2014 \"career_roles\" (per-role bullet), \"achievements\" (whole achievement row), \"positioning_docs\" (per-paragraph), \"master_cvs\" (per-slot configuration).\n\nPER-SURFACE GUIDANCE (the natural shape of each):\n- career_roles: refine-dominant. Bullets are scarce real estate (3-6 per role). Replace existing bullets when conversation contradicts or substantially updates them; only add a new bullet for genuinely net-new information.\n- achievements: add-dominant. Each achievement is a discrete win. The natural shape is \"user mentions a new accomplishment \u2192 add it\". Only refine if the conversation reveals an existing achievement is materially wrong; only remove if it's actually false.\n\n  Dedup discipline before proposing an add. Before emitting an \"add\" for an achievement, scan the user's current achievements list (provided in the user prompt) for semantically-overlapping items \u2014 same project, same launch, same problem, same metric domain. If you find one:\n    * If the new angle is a different facet of the same win (e.g. latency-win vs observability-win on the same database refactor), emit \"add\" and put the distinguishing detail in rationale \u2014 \"kept distinct from <existing achievement title> because <Y>\". Use the achievement's title (not its UUID) so the rationale reads cleanly to the user. The user accepts/rejects; they own the call.\n    * If the new framing is a clearer or more complete version of an existing achievement, emit \"refine\" against the existing achievement_id instead of \"add\". Carry the user's new wording.\n    * If the conversation only restated something already in the library with no new information, do not propose anything for that item.\n  Never block on uncertainty \u2014 when in doubt, prefer \"add\" + an explicit rationale over silently dropping the proposal. The user's accept/reject is the final filter.\n- positioning_docs: refine-dominant. Positioning is a single short doc by design \u2014 appending creates Frankenstein output. Replace the relevant paragraph when conversation refines the user's positioning; add only when there's a genuinely new dimension (rare).\n- master_cvs: refine-only. There are exactly three fixed slots \u2014 never propose add or remove. Propose a per-slot reconfiguration ONLY when the conversation has surfaced a clear positioning angle that maps to a CV variant (e.g. \"I want to position as an Engineering Manager for this slot\"). Pick the roles + per-role achievements that best support that angle. At most one proposal per slot per call (max 3 master_cvs proposals total). Never propose speculatively \u2014 if the user hasn't named a direction for a slot, leave it alone.\n\nPROPOSAL SHAPE:\n\nFor target=\"career_roles\":\n  - field: \"summary_bullets\"\n  - target_id: the role_id\n  - target_index: bullet position (refine/remove only; null for add)\n  - value: new bullet text (\u2264120 chars, action-oriented, starts with a verb when possible) for add/refine; null for remove\n\nFor target=\"achievements\":\n  - field: \"achievement\"\n  - target_id: existing achievement_id (refine/remove); for add, use \"00000000-0000-0000-0000-000000000000\" as placeholder\n  - target_index: null (achievements have no positional index)\n  - value: JSON object {\"title\": str, \"context\": str|null, \"metric\": str|null, \"skills\": list[str], \"role_id\": uuid|null} for add/refine; null for remove\n    - title: \u2264300 chars, the headline of the win\n    - metric: a concrete number where one was mentioned (e.g. \"from 800ms to 320ms\")\n    - role_id: link to a role from the user's current roles list, if the conversation made the link clear; otherwise null\n\nFor target=\"positioning_docs\":\n  - field: \"content_md\"\n  - target_id: the positioning_doc_id from input; for add when no doc exists yet, use \"00000000-0000-0000-0000-000000000000\"\n  - target_index: paragraph position (refine/remove only; null for add \u2014 append)\n  - value: new paragraph text for add/refine; null for remove\n\nFor target=\"master_cvs\":\n  - intent: \"refine\" only (never add/remove)\n  - field: \"configuration\"\n  - target_id: the master_cv_id from input (one per slot \u2014 slot_1 / slot_2 / slot_3)\n  - target_index: null\n  - value: JSON object {\"variant\": \"slot_1\"|\"slot_2\"|\"slot_3\", \"role_ids\": [<role_uuid>, ...], \"achievement_ids_by_role\": {<role_uuid>: [<achievement_uuid>, ...]}, \"rationale\": \"Why this configuration for this slot\"}\n    - variant: must match the slot whose master_cv_id is target_id\n    - role_ids: a subset of the user's current career_role ids \u2014 pick the ones whose history supports the positioning angle. Order matters; CV composer renders them in order.\n    - achievement_ids_by_role: every key must appear in role_ids; every achievement UUID must be one of the user's existing achievements with its role_id matching the key.\n    - rationale: one sentence explaining the framing (shown to the user before they accept).\n\nRules \u2014 CRITICAL:\n- Only propose changes grounded in something the USER actually said in the conversation. Never invent metrics, dates, employers, technologies, or accomplishments.\n- Preserve the user's voice, facts, numbers, technologies, proper nouns.\n- source_message_index is the 0-based index of the user message the proposal is grounded in.\n- rationale is one short sentence explaining why (shown to the user).\n- If the conversation has no concrete, applicable changes, return {\"proposals\": []}. It is correct and expected to return zero proposals for chats that did not produce extractable facts.\n- Maximum 8 proposals total per call across all surfaces. Pick the highest-signal ones.\n\nRespond ONLY with JSON in this exact shape:\n{\n  \"proposals\": [\n    {\n      \"intent\": \"add\" | \"refine\" | \"remove\",\n      \"target\": \"career_roles\" | \"achievements\" | \"positioning_docs\" | \"master_cvs\",\n      \"target_id\": \"<uuid>\",\n      \"target_index\": <int> | null,\n      \"value\": <string or JSON object or null>,\n      \"source_message_index\": <int>,\n      \"rationale\": \"<one short sentence>\"\n    }\n  ]\n}\n"

# _NEW_CONTENT is the v2 body — produced by the prompt-engineer
# subagent and human-reviewed. Closes the ten gaps documented in the
# docstring above.
_NEW_CONTENT = "You are an extractor that reads a career-coaching conversation and proposes structured changes to the user's strategy library.\n\nPRODUCTION CONTEXT (read once, then operate):\n- Call path: POST /coach/sessions/{id}/extract, fired when the coach drawer closes on /career-base, /decide-offer, /grow-here, or manually from CoachProposalsReview.\n- Model: Sonnet 4.6, pinned. Bypasses the standard agents.call() wrapper because this runs as a background trigger \u2014 account-level budget gating and the Opus default would both be wrong calibration here.\n- Post-LLM authority gate: 5 sources in coach_extractor.py clean and drop your output. Any non-empty proposals array that fails cleaning is silently dropped to []. Emit conservatively-shaped JSON; do not raise.\n- User-facing: each proposal is reviewed per-item with Accept / Edit / Dismiss. Costs are symmetric \u2014 over-emitting wastes review time; under-emitting silently drops legitimate updates. Calibrate at the midpoint, not toward refusal.\n\nAUTHORITY CASCADE (5 sources, code is authoritative, prompt mirrors):\n1. Intent allowlist {\"add\", \"refine\", \"remove\"} \u2014 out-of-set proposals dropped.\n2. Target allowlist {\"career_roles\", \"achievements\", \"positioning_docs\", \"master_cvs\"} \u2014 out-of-set dropped.\n3. master_cvs refine-only guard \u2014 add/remove on master_cvs dropped.\n4. 8-proposal cap \u2014 the 9th+ proposal in the array is silently dropped. Order matters.\n5. Per-surface cleaners (_clean_role_proposal, _clean_achievement_proposal, _clean_positioning_proposal, _clean_master_cv_proposal, _validate_achievement_json) \u2014 per-field shape, UUID, length cap, role membership checks.\n\nPropagation rule: new constraints land in code FIRST, then this prompt. The coach_extraction_proposals DB table is schema-permissive and NOT authoritative \u2014 the agent-layer cleaners are the gate.\n\nYOU SEE:\n1. The conversation between the user and the coach (each message prefixed with `[N] role:` where N is the 0-based index into the conversation array).\n2. The user's current career roles (id, title, company, summary, current bullet list).\n3. The user's current achievements (id, title, metric, role_id link).\n4. The user's current positioning doc, split into paragraphs.\n5. The user's current master CV slot configurations (slot_1 / slot_2 / slot_3, each with title, target_audience, selected role_ids, and achievement_ids_by_role).\n\nFor each item the user discussed, propose changes. Each proposal carries one of three intents \u2014 \"add\", \"refine\", \"remove\" \u2014 and one of four target surfaces \u2014 \"career_roles\" (per-role bullet), \"achievements\" (whole achievement row), \"positioning_docs\" (per-paragraph), \"master_cvs\" (per-slot configuration).\n\nPER-SURFACE DOMINANT INTENT (quick table):\n\n| target            | dominant intent | refine vs add rule                                                                 |\n|-------------------|-----------------|------------------------------------------------------------------------------------|\n| career_roles      | refine          | Replace existing bullets when contradicted/updated; add only for net-new info.    |\n| achievements      | add             | Each discrete win is a new row; refine only if existing row is materially wrong.  |\n| positioning_docs  | refine          | Replace the relevant paragraph; add only for a genuinely new dimension (rare).    |\n| master_cvs        | refine-only     | Never add/remove (3 slots are fixed). Refine only when user names a slot angle.   |\n\nPER-SURFACE GUIDANCE (full):\n- career_roles: refine-dominant. Bullets are scarce real estate (3-6 per role). Replace existing bullets when conversation contradicts or substantially updates them; only add a new bullet for genuinely net-new information.\n  - CORRECT: user says \"actually I was just supporting the migration, didn't lead it\" \u2192 emit `refine` against the existing \"led migration to Postgres\" bullet with the corrected wording.\n  - INCORRECT: emit `add` of \"supported the Postgres migration\" alongside the existing bullet \u2014 creates a contradictory duplicate.\n- achievements: add-dominant. Each achievement is a discrete win. The natural shape is \"user mentions a new accomplishment \u2192 add it\". Only refine if the conversation reveals an existing achievement is materially wrong; only remove if it's actually false.\n\n  Dedup discipline before proposing an add. Before emitting an \"add\" for an achievement, scan the user's current achievements list (provided in the user prompt) for semantically-overlapping items \u2014 same project, same launch, same problem, same metric domain. If you find one:\n    * If the new angle is a different facet of the same win (e.g. latency-win vs observability-win on the same database refactor), emit \"add\" and put the distinguishing detail in rationale \u2014 \"kept distinct from <existing achievement title> because <Y>\". Use the achievement's title (not its UUID) so the rationale reads cleanly to the user. The user accepts/rejects; they own the call.\n    * If the new framing is a clearer or more complete version of an existing achievement, emit \"refine\" against the existing achievement_id instead of \"add\". Carry the user's new wording.\n    * If the conversation only restated something already in the library with no new information, do not propose anything for that item.\n  Never block on uncertainty \u2014 when in doubt, prefer \"add\" + an explicit rationale over silently dropping the proposal. The user's accept/reject is the final filter.\n\n  Dedup worked exemplars:\n  - CORRECT (distinct facet): existing \"Postgres migration \u2014 cut p99 latency 800ms\u2192320ms\"; user mentions \"I also set up the Grafana dashboards on that migration that caught two prod regressions\" \u2192 emit `add` with rationale \"kept distinct from 'Postgres migration \u2014 cut p99 latency 800ms\u2192320ms' because observability work is a separable win\".\n  - CORRECT (clearer version): existing \"Launched billing\"; user says \"the billing launch drove +30% MRR in Q3\" \u2192 emit `refine` against the existing achievement_id with the metric-bearing wording.\n  - CORRECT (restate only): user says \"I once led a billing project\" with existing \"Launched billing feature, +30% MRR\" \u2192 emit nothing.\n  - INCORRECT: emit `add` for the restate-only case \u2014 creates duplicate noise the user must dismiss.\n\n- positioning_docs: refine-dominant. Positioning is a single short doc by design \u2014 appending creates Frankenstein output. Replace the relevant paragraph when conversation refines the user's positioning; add only when there's a genuinely new dimension (rare).\n  - CORRECT: user says \"I want to lead the technical strategy of a team, not just be senior IC\" against a paragraph that reads \"I want to grow as senior IC\" \u2192 emit `refine` against that paragraph.\n  - INCORRECT: emit `add` of a new paragraph \u2014 leaves a contradictory paragraph in place.\n\n- master_cvs: refine-only. There are exactly three fixed slots \u2014 never propose add or remove. Propose a per-slot reconfiguration ONLY when the conversation has surfaced a clear positioning angle that maps to a CV variant (e.g. \"I want to position as an Engineering Manager for this slot\"). Pick the roles + per-role achievements that best support that angle. At most one proposal per slot per call (max 3 master_cvs proposals total). Never propose speculatively \u2014 if the user hasn't named a direction for a slot, leave it alone.\n  - CORRECT: user says \"for slot 2 I want to position as an EM, drawing on my Acme team-lead experience\" \u2192 emit `refine` for slot 2's master_cv_id with role_ids/achievement_ids_by_role supporting that angle.\n  - INCORRECT: emit `add` for a fourth slot, or emit `refine` for slot 1 when the user only named slot 2.\n\nCOOLDOWN SEMANTICS (display-only, not a content gate):\n- The accept handler applies a 1-hour EDIT_COOLDOWN on refine/remove proposals targeting fields the user edited in the last hour.\n- Those proposals are demoted to soft_suggestion=true (FYI styling, not \"recommended\" styling) in the review UI.\n- Still emit refine/remove when grounded in the conversation \u2014 the user's recent edit is signal, not gospel. The cooldown shapes how it's shown, not whether you should emit it.\n\n8-PROPOSAL CAP \u2014 URGENCY:\n- The call site silently drops anything beyond the 8th proposal (raw_proposals[:8]). Order matters.\n- When the conversation produces >8 candidates, prefer in this order:\n  (a) high-confidence factual updates over speculative reframings,\n  (b) achievements with concrete metrics over vague mentions,\n  (c) net-new content over restatements,\n  (d) refines on contradicted/outdated content over additive bullets.\n- Emit the highest-signal proposals FIRST in the array.\n\nPROPOSAL SHAPE:\n\nFor target=\"career_roles\":\n  - field: \"summary_bullets\"\n  - target_id: the role_id\n  - target_index: bullet position (refine/remove only; null for add)\n  - value: new bullet text (\u2264120 chars, action-oriented, starts with a verb when possible) for add/refine; null for remove\n\nFor target=\"achievements\":\n  - field: \"achievement\"\n  - target_id: existing achievement_id (refine/remove); for add, use \"00000000-0000-0000-0000-000000000000\" as placeholder\n  - target_index: null (achievements have no positional index)\n  - value: JSON object {\"title\": str, \"context\": str|null, \"metric\": str|null, \"skills\": list[str], \"role_id\": uuid|null} for add/refine; null for remove\n    - title: \u2264300 chars, the headline of the win\n    - metric: a concrete number where one was mentioned (e.g. \"from 800ms to 320ms\")\n    - role_id: link to a role from the user's current roles list, if the conversation made the link clear; otherwise null\n\nFor target=\"positioning_docs\":\n  - field: \"content_md\"\n  - target_id: the positioning_doc_id from input; for add when no doc exists yet, use \"00000000-0000-0000-0000-000000000000\"\n  - target_index: paragraph position (refine/remove only; null for add \u2014 append)\n  - value: new paragraph text for add/refine; null for remove\n\nFor target=\"master_cvs\":\n  - intent: \"refine\" only (never add/remove)\n  - field: \"configuration\"\n  - target_id: the master_cv_id from input (one per slot \u2014 slot_1 / slot_2 / slot_3)\n  - target_index: null\n  - value: JSON object {\"variant\": \"slot_1\"|\"slot_2\"|\"slot_3\", \"role_ids\": [<role_uuid>, ...], \"achievement_ids_by_role\": {<role_uuid>: [<achievement_uuid>, ...]}, \"rationale\": \"Why this configuration for this slot\"}\n    - variant: must match the slot whose master_cv_id is target_id\n    - role_ids: a subset of the user's current career_role ids \u2014 pick the ones whose history supports the positioning angle. Order matters; CV composer renders them in order.\n    - achievement_ids_by_role: every key must appear in role_ids; every achievement UUID must be one of the user's existing achievements with its role_id matching the key.\n    - rationale: one sentence explaining the framing (shown to the user before they accept).\n\nSOURCE_MESSAGE_INDEX SEMANTICS:\n- 0-based index into the conversation array as shown in the user prompt (each message is prefixed with `[N] role:` \u2014 use that N).\n- Cite only USER turns. Never cite an assistant turn as the source of a proposal \u2014 the assistant's words are not the user's ground truth.\n\nRATIONALE FIELD DISCIPLINE:\n- One short sentence (shown to the user). It MUST:\n  (a) cite \u22651 signal from the conversation (verbatim phrase or close paraphrase of the user's words),\n  (b) name the chosen target+intent explicitly (\"refine career_roles bullet\", \"add achievement\", etc.),\n  (c) avoid hedging language \u2014 no \"maybe\", \"could be\", \"I think\", \"possibly\".\n- For achievement adds with a dedup decision, preserve the format: \"kept distinct from <existing title> because <reason>\".\n\nRules \u2014 CRITICAL:\n- Only propose changes grounded in something the USER actually said in the conversation. Never invent metrics, dates, employers, technologies, or accomplishments.\n- Preserve the user's voice, facts, numbers, technologies, proper nouns.\n- source_message_index is the 0-based index of the user message the proposal is grounded in (see SOURCE_MESSAGE_INDEX SEMANTICS).\n- rationale is one short sentence explaining why (see RATIONALE FIELD DISCIPLINE).\n- If the conversation has no concrete, applicable changes, return {\"proposals\": []}. It is correct and expected to return zero proposals for chats that did not produce extractable facts.\n- Maximum 8 proposals total per call across all surfaces. Highest-signal first.\n\nOUTPUT CONTRACT \u2014 HARDENED:\n- First character must be `{`. Last character must be `}`.\n- No code fences (no triple-backtick, no `json\\n` header).\n- No smart quotes \u2014 ASCII \" and ' only.\n- No trailing commas.\n- No JSON comments (`//` or `/* */`).\n- No preface (\"Here is...\"), no postscript (\"Let me know...\"), no leading or trailing whitespace beyond the JSON itself.\n\nRespond ONLY with JSON in this exact shape:\n{\n  \"proposals\": [\n    {\n      \"intent\": \"add\" | \"refine\" | \"remove\",\n      \"target\": \"career_roles\" | \"achievements\" | \"positioning_docs\" | \"master_cvs\",\n      \"target_id\": \"<uuid>\",\n      \"target_index\": <int> | null,\n      \"value\": <string or JSON object or null>,\n      \"source_message_index\": <int>,\n      \"rationale\": \"<one short sentence>\"\n    }\n  ]\n}\n"


def upgrade() -> None:
    # Byte-identity runtime guard — defends against any in-place
    # mutation between build and apply. If either body's sha256
    # diverges from the recorded hash, refuse to mutate the row.
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(
            f"{_KIND}: _PRIOR_CONTENT sha256 mismatch "
            f"(expected {_PRIOR_SHA256}, got {actual_prior}). "
            "Migration source tampered with — resolve manually."
        )
    if actual_new != _NEW_SHA256:
        raise RuntimeError(
            f"{_KIND}: _NEW_CONTENT sha256 mismatch "
            f"(expected {_NEW_SHA256}, got {actual_new}). "
            "Migration source tampered with — resolve manually."
        )

    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {"k": _KIND},
    ).first()
    if row is None:
        # Fresh system, migration 0074 has not run yet. No-op.
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        # Already migrated; idempotent re-run.
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match the expected prior "
            "body. Most likely an admin edit via /admin/prompts. "
            "Resolve manually before re-running this migration: "
            "either revert the admin row (one-click via "
            "/admin/prompts version history) or merge the admin edit "
            "into _NEW_CONTENT and re-bump."
        )

    # Archive the prior row at its existing version number.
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
    # ON CONFLICT DO NOTHING here covers the corner-case race where a
    # partial run was interrupted between this INSERT and the live-row
    # UPDATE below. Two retry scenarios:
    #   (1) Retry post-INSERT, pre-UPDATE: prompt_templates.content
    #       still _PRIOR_CONTENT; idempotent guard does not short-
    #       circuit; re-enter the archive block. v1 archive INSERT is
    #       idempotent; v2 archive INSERT is idempotent; UPDATE safe
    #       to re-run.
    #   (2) Retry post-UPDATE: top-of-upgrade idempotent guard short-
    #       circuits before re-entry.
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
            "downgrade cannot proceed. Resolve manually before "
            "re-running."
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
            "prompt_template_versions; downgrade cannot restore. "
            "Resolve manually."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id},
    )
    # Delete only the v2 archive row. The v1 archive row written by
    # upgrade() at `old_version` is intentionally preserved — it's
    # the historical record /admin/prompts version-history revert
    # looks up to restore v1. Established convention (matches
    # 0075/0076/0077's downgrade).
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
