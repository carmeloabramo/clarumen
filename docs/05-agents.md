# Agents

All LLM tasks live in `backend/app/agents/`. Each agent is a Python module with one primary function that takes structured inputs, calls the Anthropic API, and returns validated output.

## Agent inventory

| File | Task | Input | Output |
|------|------|-------|--------|
| `normalizer.py` | Parse a raw job ad into structured JSON | Raw ad text | `NormalizedJob` schema |
| `assessor.py` | Score a job against the career base | Job + full career base | `AssessmentResult` schema |
| `tailoring.py` | Generate a tailored CV for a specific role | Job + assessment + master CV variant | Markdown CV |
| `interview.py` | Generate interview prep for a job | Job + assessment + career base | Markdown notes |
| `coach.py` | Career coaching conversation turn | Conversation history + career base | Assistant message |
| `cv_splitter.py` | Split a pasted CV into themed master CV drafts (per-profile, slot-based) | Raw CV text | Three `MasterCV` slot drafts |
| `classifier.py` | Classify a job by type, seniority, domain | Normalized job | Classification labels |
| `enrich.py` | Enrich a job record with additional context | Normalized job | Enriched fields |
| `linkedin.py` | Generate a LinkedIn summary update | Career base | Markdown summary |
| `pricing.py` | Estimate compensation range for a role | Job + location | Comp estimate |
| `safety.py` | Content safety check before sending to LLM | Any text | Pass / flagged |

## Common patterns

### Prompt caching

The shared helper `_strategy_context(db, profile_id)` in `backend/app/agents/__init__.py` loads every per-profile asset (Career Base, master CVs, achievements, positioning, personality results — Big5, RIASEC, Schwartz, WLCS) and assembles a single markdown context block. Every agent that needs profile context passes it as the **second system block** with ephemeral cache:

```python
system = [
    {"type": "text", "text": AGENT_SYSTEM_PROMPT},  # task prompt, small
    {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
]
```

Anthropic caches the strategy block across requests for the same profile (~80% cost reduction on repeated calls). The cache is automatically invalidated when any underlying asset is edited (since the assembled text changes). Personality results are rendered with brief interpretive guidance for the model.

### JSON output validation

Agents that return structured data (assessor, normalizer) validate the LLM response against a Pydantic model. If parsing fails, the agent retries once with a stricter instruction. If it fails again, it raises a `ValueError` that surfaces to the API layer as a 500.

```python
try:
    result = AssessmentResult.model_validate_json(raw_response)
except ValidationError:
    # retry with stricter prompt
    ...
```

### Thinking budget

Different tasks get different Claude thinking budgets, trading cost for reasoning depth:

| Task | Budget |
|------|--------|
| Job normalization | Low (fast, structured extraction) |
| CV tailoring | Medium |
| Assessment | High (the differentiator — needs deep reasoning) |
| Interview prep | Medium |
| Coaching turn | Medium |

### Model

All agents use `claude-opus-4-7` via the `LLM_MODEL` env var. Configured centrally in `agents/__init__.py::_default_model()`. Don't hardcode model strings in individual agent files. An LLM model audit (Phase 2 roadmap) will route cheaper operations (classification, CV splitting) to faster/smaller models.

### Coach session persistence

The career-coach conversation is persistent. `coach_sessions` table stores the message array, phase (chat/synthesis), focus notes, and synthesis output. The API layer (`backend/app/api/coach.py`) owns five endpoints: `GET /coach/sessions/current`, `POST /coach/sessions`, `POST /coach/sessions/{id}/message`, `POST /coach/sessions/{id}/synthesize`, `POST /coach/sessions/{id}/close`. The frontend hydrates from the latest open session on mount, so a refresh resumes mid-chat.

### Coach session-to-session memory (since `0067_coach_memory`)

The `coach_memory` table holds one rolling LLM-distilled digest per `(account_id, context)`. On `POST /coach/sessions/{id}/close`, `agents.coach_memory.compact_coach_memory()` fires inline via Haiku 4.5 (`coach_memory_compact` prompt, pinned `model='claude-haiku-4-5-20251001'`): it reads the prior digest + the closing session's focus_notes, last 20 user turns, and synthesis JSONB if present, and produces an updated markdown digest with three fixed H3 sections (`### Stable themes`, `### Open threads`, `### Recent shifts`). Assistant turns are excluded from the compaction input — folding LLM-generated paraphrase back into a memory digest amplifies drift; the candidate's own words are the signal. Idempotent on `closed_session.id` via `source_session_ids` JSONB membership; compaction failures are logged + swallowed so the close path stays robust.

The digest is injected into every coach turn by `agents.coach._build_system()` as a separate `cache_control: ephemeral` system block **after** the strategy block. Importantly, this is NOT folded into `_strategy_context` — the strategy block is context-independent by hard contract (see the comment block around `_strategy_context` line 449 that forbids context-keyed mutation; the addendum mechanism for `career_base` / `offer_decision` / `promotion` depends on byte-stability across contexts). Per-context isolation is deliberate: a promotion conversation's digest does not pollute an offer_decision prompt. Cross-context "universal memory" is a future Phase 1.7+ question.

The `GET /coach/memory?context=<context>` endpoint surfaces the digest read-only for the `CoachMemoryCard` panel in `CareerCoach.tsx`. No edit/forget/pin controls this ship — that's the deferred "AI memory UX layer" item on the roadmap.

### Prompts location

All agent prompts live as `PromptTemplate` rows in the database, fetched per-call via `_prompt(db, kind)` with a 60s in-memory cache. Editable via the admin UI at `/admin/prompts`. Known kinds: `normalize_ad` (v4 since `0068_normalize_ad_v4_audit` — Phase 1.6.d round-2 audit closes ten production-driven gaps additively with no schema changes; the only field bumped between v3 and v4 is the prompt body itself, downstream `.get()`-based reads stay correctness-safe), `assessment` (v3 since `0069_assessment_v3_audit` — Phase 1.6.d audit #2 closes ten gaps within the frozen Pydantic schema at `backend/app/schemas/assessment.py`: `quote`-vs-`talking_point` worked-example pair, regulated/niche severity override, ≥3-sentence delayed-read rationale, tier-B energy-flagged sub-case, tightened `stretch`, expanded hidden_signals taxonomy, mood-as-corroboration-only, `recommended_cv_slot` tiebreaker, hardened output contract, coverage rule), `tailoring` (v3 since `0072_tailoring_v3_audit` — first audit outside the original Phase 1.6.d four-audit queue; closes eleven gaps within the Markdown output contract: title/reporting-line/scope inflation prohibition + responsibility-synthesis prohibition + cross-role bullet merging prohibition + bias-free framing block (ported from `0055_cv_composer_v2_hardening`), regulated-domain awareness aligning with assessor v3's regulated/niche blocker override, energy/culture framing rule aligning with assessor v3's expanded hidden_signals, anti-padding rule with token-budget annotation, CORRECT/INCORRECT worked example, mood-logs opacity rule, WeasyPrint render-safety discipline, configurator-derived master CV awareness), `interview_prep` (v3 since `0070_interview_prep_v3_audit` — Phase 1.6.d audit #3 closes eight gaps within the implicit five-H2 output contract: how-to-read-the-assessment preamble for v3 assessor rationale, severity-branched concerns (regulated-domain blockers produce honest-disqualification + should-you-take-this-interview callout instead of bridging mitigation), energy-flagged tier-B rhythm probes, hidden_signals worked examples 3→13, STAR worked-example pair, length budget under max_tokens=6000, skim-readability bold-lead rules, H2/H3-only renderer-safety), `cv_splitter` (v2 since `0071_cv_splitter_v2_audit` — Phase 1.6.d audit #4, closes the phase. Ten gaps within the call-site-defined schema invariant: modal-distribution anchor + 18-month decision rubric, CORRECT/INCORRECT fabrication-test exemplar, anti-padding rule for 12k max_tokens ceiling, title disambiguation via em-dash qualifier, strongest-first ordering, tone calibration matching source CV's register, hardened output contract, consequence anchor, anti-RIASEC-drift rule, configurator-readiness role-line norm), `coach_system`, `coach_synthesis`, `cover_letter` (v2 since `0073_cover_letter_v2_audit` — Phase 1.6.e audit #2; eleven additive gaps closed within the four-paragraph output contract (Hook / Fit / Motivation / CTA preserved): title/reporting-line/scope inflation prohibition, responsibility-synthesis prohibition with worked example, bias-free framing (gap-language non-euphemism + protected-class non-inference), regulated-domain awareness banning buffer adjectives ("extensive"/"deep"/"seasoned"), energy/culture framing rule (the central rule — paired CORRECT/INCORRECT example anchored to the candidate's positioning data), 350-word cap reframed as ceiling-not-target with anti-padding rule, mood/reflection opacity rule, configurator-derived master CV awareness, render-safety discipline, motivation paragraph evidence anchor), `coach_career_base_addendum`, `coach_offer_decision_addendum`, `coach_offer_decision_synthesis`, `coach_promotion_addendum`, `coach_promotion_synthesis`, `coach_memory_compact`, `intent_classifier` (v2 since `0077_intent_classifier_v2_audit` — Phase 1.6.f audit #3. Classifies a candidate's onboarding statement as `optimizer` / `searcher` / `unclear`. First call()-routed audit under Phase 1.6.f. **Symmetric-cost classifier** — Asymmetric Recall Bias does NOT apply (confirms the calibrate-per-prompt lesson from the topic_classifier v2 ADR). **First forward-application of the authority-direction convention**: split authority across Pydantic regex `^(optimizer|searcher)$` at `api/accounts.py:567` (persisted-write boundary; `unclear` rejected here) + agent path-guard tuple at `classifier.py:22-23` (runtime output; tolerates `unclear` transient); prompt MIRRORS the agent guard. Seven gap closures: four-case edge taxonomy (career-pivoter / returner-from-leave / in-place-grower / early-career-with-no-direction), multi-direction ambiguity rule, three CORRECT/INCORRECT exemplar pairs, rationale field discipline (signal-citation + path-naming + no-hedging), hardened output contract, production-context paragraph, authority-direction cascade declaration. Originally hardcoded as `classifier.py::INTENT_CLASSIFIER_SYSTEM`, lifted into `prompt_templates` via 0074; Opus default. No bootstrap fallback — classifier.py reads `get_prompt` directly; the audit touches only the DB row, no agent-file changes), `coach_extractor` (v2 since `0078_coach_extractor_v2_audit` — Phase 1.6.f audit #4. Extracts Add / Refine / Remove proposals across career_roles / achievements / positioning_docs / master_cvs from a coach session. **First audit on a Sonnet-pinned prompt** + **most-fragmented split-authority cascade so far** (5 code-side sources: intent allowlist, target allowlist, master_cvs refine-only guard, 8-proposal cap, per-surface cleaners). Symmetric-cost classifier — Asymmetric Recall Bias deliberately NOT applied. Ten additive gap closures: numbered 5-source authority cascade in the prompt body, per-surface CORRECT/INCORRECT exemplar pairs for all four surfaces, cooldown semantics surfaced as display-only, 8-proposal cap urgency with prioritisation order, source_message_index clarified against `[N] role:` prefix, per-surface dominant-intent as a compact 4-row table, achievement dedup discipline tightened with three CORRECT + one INCORRECT exemplar, rationale field discipline tightened, hardened output contract, production-context paragraph naming Sonnet 4.6 pin + call() bypass rationale + post-LLM authority gate. Originally hardcoded as `coach_extractor.py::_SYSTEM`, lifted into `prompt_templates` via 0074; pinned to Sonnet 4.6 (Opus default would be a 5× cost regression for a background trigger); bypasses `call()` because account-level budget gating + Opus default would both be wrong for a background-triggered extractor), `enrich_clean` (v1 since 0074 — restructures pasted career text into clean markdown without inflation; previously hardcoded as `enrich.py::CAREER_BASE_CLEAN_SYSTEM`; Opus default), `role_summary_restructurer` (v2 since `0079_role_summary_restructurer_v2_audit` — Phase 1.6.f audit #5. Restructures free-flow role prose into 3-6 short bullets for the Career Base timeline card. Third + final audit on an optional-`db` agent. **First ship to apply ALL FOUR audit conventions in one go** (byte-identity, authority-direction, Builder extraction, PRODUCTION CONTEXT). **First audit with explicit asymmetric floor/ceiling**: 3-bullet floor is prompt-only (cleaner does NOT pad); 6-bullet ceiling is code-enforced (`cleaned[:6]` truncates silently). Symmetric-cost classifier — Asymmetric Recall Bias NOT applied. Seven gap closures: PRODUCTION CONTEXT block, 4-source authority cascade + asymmetric-floor caveat, thin-prose/rich-prose exemplars, anti-fabrication exemplar, language-preserve exemplar, hardened output contract, verb-first discipline with passive/active exemplar. Originally hardcoded as `role_summary_restructurer.py::_SYSTEM`, lifted into `prompt_templates` via 0074; pinned to Haiku 4.5; bypasses `call()` (cheap synchronous reshape; runs from migration 0040 backfill); accepts optional `db` kwarg with `_BOOTSTRAP_SYSTEM` fallback preserving the migration-0040 backfill path — fallback stays at v1, production reads v2 from DB row), `safety_distress` (v2 since `0075_safety_distress_v2_audit` — Phase 1.6.f audit #1, first per-prompt audit on the six newly-seeded prompts. Eight additive gaps closed within the JSON output contract: multi-turn trajectory worked example, head+tail sampling marker awareness ported from topic_classifier v1, performative-vs-literal disambiguation, severity-boundary CORRECT/INCORRECT exemplar pairs anchored to eval cases, grief-language disambiguation, **asymmetric recall bias as a named CORE PRINCIPLE** (the audit's conceptual centrepiece — missing a true-high is unrecoverable, false-flagging is recoverable; the prompt explicitly biases upward at boundary calls), hardened output contract (first-char `{`, last-char `}`, no fences/smart-quotes/trailing-commas — critical because the call-site fails open on parse error), production-context paragraph. Originally hardcoded as `safety.py::_SYSTEM`, lifted into `prompt_templates` via 0074 (Phase 1.6.e #3 bootstrap); pinned to Haiku 4.5; bypasses `call()`; accepts optional `db` kwarg with `_BOOTSTRAP_SYSTEM` fallback for eval-test paths — the fallback stays at v1, so eval tests read v1 from the inline fallback while production reads v2 from the DB row), `topic_classifier` (v2 since `0076_topic_classifier_v2_audit` — Phase 1.6.f audit #2. Nine additive gaps closed within the JSON output contract: **Asymmetric Recall Bias as a named CORE PRINCIPLE** (calibrated milder than safety_distress's — bias toward blocking on ambiguity only), jailbreak pattern taxonomy aligned with `services/injection_filter.py` (8 labels), career-shaped wrapper detection with worked example, career-vs-borderline disambiguation (SQL exemplar pair), meta-question carve-out, three CORRECT/INCORRECT exemplar pairs anchored to eval cases, reason-field 10-value taxonomy (makes `agent_refusals` queue aggregable in `/admin/moderation`), hardened output contract, production-context paragraph naming Layer 2 position. Originally hardcoded as `topic_classifier.py::_SYSTEM`, lifted into `prompt_templates` via 0074; pinned to Haiku 4.5; bypasses `call()`; accepts optional `db` kwarg with `_BOOTSTRAP_SYSTEM` fallback for eval-test paths — fallback stays at v1, so eval tests read v1 from the inline fallback while production reads v2 from the DB row). **With migration 0074, all thirteen DB-stored prompts now live in `prompt_templates`** — the audit-arc backlog is closed; the six new prompts are audit-ready under the same content-based-guard pattern, queued as the next ship class on need-driven cadence.

**Version-field semantics + seed.py bootstrap convention.** `prompt_templates.version` (integer) counts content-bumps that the migration's idempotency check ACTUALLY fired — i.e. where `old_content` did NOT already match the migration's target body. Migrations that short-circuit on content match (because `backend/app/services/seed.py:DEFAULT_PROMPTS` already seeded a row whose content happens to equal the migration's target body) do NOT bump the version field. As a result, reading the version integer as "how many migrations have targeted this kind" undercounts the true history depth — the canonical history lives in `prompt_template_versions`, indexed by `(template_id, version)`. The admin UI at `/admin/prompts` uses the version field for display + one-click revert lookup only; nothing in the runtime path depends on its absolute value. `seed.py:DEFAULT_PROMPTS` is bootstrap-only — read once by `0011_platform_model.py` via `INSERT … ON CONFLICT DO NOTHING` on first creation of the database. The inline `*_PROMPT_V*` constants there are frozen at first-seed content per kind. Current canonical prompt content lives in the latest migration that touches each kind (Phase 1.6.d audits in `0068`-`0071`, Phase 1.6.e audits in `0072`-`0073`; earlier hardening in `0046` / `0048` / `0049` / `0055` / `0063`). Do not edit the inline constants in `seed.py` when bumping a prompt — the bootstrap-frozen constraint is intentional; see the `2026-05-20` ADR in `docs/13-decisions.md`.

**Byte-identity assertion for `_PRIOR_CONTENT` in audit migrations.** Each Phase 1.6.d / 1.6.e audit migration's `_PRIOR_CONTENT` constant is extracted from the prior seeding migration via the Python builder script that lives ephemerally in `%TEMP%` (uses `re.search` against the constant name + a triple-quoted-string capture group, then `json.dumps()` to embed the body as a JSON-quoted Python string literal). The `re.search` + `json.dumps` round-trip is implicitly byte-preserving — what you extract is what gets written into the migration body. But the guarantee is incidental, not load-bearing. The next audit ship's builder script should add an explicit byte-identity assertion (e.g. `assert _PRIOR_CONTENT == hashlib.sha256(extracted).hexdigest()` against a known-good hash, or simply `assert _PRIOR_CONTENT == open(source_migration).read_text().split("...prior body marker...")` against the raw source) BEFORE writing the migration file. One silent copy-paste divergence at any Unicode character boundary would cause the admin-edit guard to fire on every deployment and block the upgrade — a hard `RuntimeError` from migration 0NNN's `upgrade()`. The implicit guarantee has held across six audit ships (0068-0073); making it explicit closes the failure mode for future builders. See the `2026-05-20` postmortem on commit `3369e61` (cover_letter v2 audit) for the originating lesson.

**Builder extraction logic inlined in audit migration docstrings.** Builder scripts that produce audit migrations have been ephemeral across all four audit ships to date — they lived in `%TEMP%/build_NNNN.py` and were not checked in. The migration's `_PRIOR_CONTENT` and `_NEW_CONTENT` literals + their sha256 hashes preserve VERIFICATION (the runtime byte-identity guard catches any drift), but do NOT preserve RECONSTRUCTION (the regex pattern, the JSON-literal parser, and any non-trivial extraction logic are gone after `%TEMP%` is cleared). Starting with migration `0077_intent_classifier_v2_audit`, every audit migration's docstring MUST carry a "Builder extraction" section naming: (a) the source file the `_PRIOR_CONTENT` was read from; (b) the source location within that file (constant name, list entry, etc.); (c) the extraction logic in 1-2 sentences (regex pattern, hand-walked escape parser, etc.). Apply forward to coach_extractor / role_summary_restructurer / enrich_clean audits. The convention costs ~5 docstring lines per migration and saves a future engineer from "no longer recoverable" if they need to audit how a body was extracted years later. Originated in the `2026-05-20` postmortem on commit `25a750e` (intent_classifier v2 audit). The 0074-0076 migrations do NOT carry this section retroactively — the sha256 hashes are sufficient for the verification load-bearing property; the reconstruction property starts being preserved from 0077 forward.

**Audit-builder scripts must guard against literal triple-quote sequences in docstring prose.** Surfaced by the `2026-05-20` postmortem on commit `d95dcf9` (role_summary_restructurer v2 audit) — and recurred during that postmortem's own ADR-append script for the exact same reason. The trap: any Python file (audit migration, builder script, ADR-appender, doc-updater) that includes prose discussing triple-quote sequences must avoid the literal sequence in its source — the literal terminates the outer Python string prematurely, producing a parse-time SyntaxError. **Two reusable mitigations**: (1) audit-builder scripts should assert `assert '\\"\\"\\"' not in DOCSTRING_BODY` (or equivalent) before writing the migration file, failing loud at build time rather than at first `python -m py_compile`; (2) any auxiliary script (ADR text, doc updates) that discusses triple-quote sequences in prose should use the list-of-strings + `"\\n".join(LINES)` pattern instead of raw triple-quoted strings — the list pattern is fragile-proof. Apply forward to: the 0080 enrich_clean audit-builder; any future audit migration whose Builder extraction section references regex patterns; any future postmortem ADR that discusses this trap. Codified as a fifth parallel convention to byte-identity / authority-direction / builder-extraction / PRODUCTION CONTEXT bypass-rationale.

**PRODUCTION CONTEXT in the prompt body must name the bypass / pinned-model rationale for any agent that diverges from defaults.** Surfaced by the `2026-05-20` postmortem on commit `3665e87` (coach_extractor v2 audit). The migration docstring is invisible from `/admin/prompts` — a future operator reading the live DB row sees ONLY the prompt body, not the audit-time context. For any agent that (a) pins a non-Opus-default model, (b) bypasses the `agents.__init__.call()` wrapper, or (c) carries any other production-context deviation that affects how the prompt should be calibrated, the v2 (or later) prompt body MUST carry a "PRODUCTION CONTEXT" block naming the rationale. Examples: coach_extractor's PRODUCTION CONTEXT names the Sonnet 4.6 pin + the call() bypass rationale + the post-LLM authority gate + the silent-drop-to-empty failure mode. Apply forward to: `career_brief_compose` (the only other Sonnet-pinned prompt) when audited; `safety_distress` / `topic_classifier` / `role_summary_restructurer` (Haiku-pinned + call() bypass) at their next bump; `coach_extractor` and `enrich_clean` on any future audit. Codified as a parallel convention to byte-identity / authority-direction / builder-extraction.

**Audit-migration `_PRIOR_CONTENT` must come from the post-prior-migration DB state, not from `seed.py`.** Surfaced by the 2026-05-20 NAS-restore incident (commit `a8c1b30`). The bootstrap-frozen convention from commit `2b87804` says `seed.py:DEFAULT_PROMPTS` is the FIRST-SEED reference — bootstrap migrations 0011 reads it once via `INSERT ... ON CONFLICT DO NOTHING`. Subsequent content-mutating migrations like `0054_data_envelope_anchor` (which prepended a 412-char "DATA HANDLING:" anchor to every agent prompt that sees user content) modify the DB row WITHOUT touching `seed.py`. As a result, the canonical post-0054 DB content for `normalize_ad`, `assessment`, `tailoring`, `cover_letter`, `interview_prep`, `cv_splitter`, `cv_composer`, `linkedin`, `coach_system` is `_ANCHOR + seed_content`, NOT just `seed_content`. Audit migrations 0068-0073 were authored extracting their `_PRIOR_CONTENT` from `seed.py`'s constants (missing the anchor), so when the migrate service tried to run them against a production DB, the content-based-guard fired with "live content does not match the expected prior body" — blocking the entire upgrade chain. **The rule going forward**: when authoring an audit migration that touches a prompt previously modified by a content-mutating migration (0054 for the data-envelope anchor, 0046/0048/0049/0055/0063 for various coach + cv_composer bumps), extract `_PRIOR_CONTENT` from the most recent migration that left the row in its canonical state — typically by chaining the relevant migrations' deltas, or by querying a local DB that has all migrations through `down_revision` applied. `seed.py` is ONLY safe as the reference when no intermediate migration has touched the row. Apply forward to any audit on `cv_composer` (hardened in 0055), `coach_system` (bumped in 0048/0049/0063), or any future audit on the nine 0054-anchored prompts.

**Authority direction in audit migrations that share taxonomies.** When an audit migration's prompt body mirrors a label / enum / regex / allowlist that ALSO lives in code (e.g. a Pydantic schema, an enum class, a regex taxonomy, a CHECK constraint allowlist), the audit migration's docstring MUST declare which source is authoritative. State the propagation direction explicitly: "X is authoritative; this prompt mirrors. If X gains a new pattern, port to this prompt in a v3 audit. The inverse is forbidden." Concrete examples already established: `topic_classifier` v2 (migration 0076) mirrors `services/injection_filter.py`'s 8-label regex taxonomy — injection_filter is authoritative; the classifier prompt mirrors; the persisted-write boundary owns new patterns. Apply forward to: `intent_classifier` audits (mirrors the `intent_path` enum in `accounts.intent_path` CHECK constraint — DB is authoritative), `coach_extractor` audits (mirrors the four target-table allowlist + the Pydantic schemas for each surface — code is authoritative), `assessor` audits (mirrors the `schemas/assessment.py` Literal sets — Pydantic is authoritative). Naming the direction prevents accidental authority inversion in future audits where a reader might forget which gate owns the source of truth. Originated in the `2026-05-20` postmortem on commit `54729dd` (topic_classifier v2 audit).

**Coach base prompt guards (v2 since `0048_coach_system_v2_guards`).** The base `coach_system` prompt carries three behavioural guards beyond OARS / GROW / depth-gate: (1) factual-claim refusal — coach does not guess salary benchmarks, market conditions, employment law, immigration rules, or company-specific layoff/hiring rumours; redirects to a primary source (Levels.fyi / Glassdoor / Payscale / employment lawyer / immigration lawyer / company careers page) and asks what underlying decision is driving the question. (2) Harassment / discrimination soft-escalation — validates first, names the boundary (this is beyond career coaching), points to HR / employment lawyer / union / EAP, then offers adjacent search-strategy / exit-timing / interview-framing coaching only if the user wants it; never advises on legal strategy or case merit. (3) CV / narrative honesty — helps frame firings, gaps, short tenures, demotions authentically; never via a lie or an omission a reasonable employer would consider deceptive in a reference check. The guards are layered before the existing `Rules:` section in the prompt; v1 stays in `prompt_template_versions` for audit and quick revert via `/admin/prompts`.

**Language flow (Phase 1.5 i18n — two-knob model since 0028).** Two account-level preferences drive the language choices: `accounts.interface_language` (UI + coach + magic-link email + personal-artefact agents) and `accounts.cv_language` (default language for generated CVs + cover letters; typically `'en'` as a business default).

`backend/app/agents/__init__.py::_language_directive(language)` returns a system-block string instructing the model to respond in the named language while keeping JSON keys, enum values, slot identifiers, tier letters, and proper nouns in their original form. `_language_directive("en")` and `_language_directive(None)` both return `None` — English is the prompts' default voice, so no extra instruction is appended.

Personal-artefact agents (coach, assessor, interview prep, cv splitter) call `_language_directive(_account_interface_language(db, profile_id))` and append it to their `system_blocks` list.

Job-artefact agents (tailoring, cover_letter) accept an optional `target_language` parameter; the API endpoints' request body also accepts `target_language`. Resolution order: `body.target_language` → `_account_cv_language(db, profile_id)` (default). The frontend confirmation modal in `TailoringView` / `CoverLetterView` (Phase B) sets `body.target_language` when the user picks the JD's language for a specific call, otherwise the agent defaults to the account's `cv_language`.

The `normalize_ad` agent does not receive the directive: its output JSON is a fixed schema and its prompt instead detects the JD's language as one of its output fields (`detected_language` ∈ `{en, it, es, fr, de, pt, nl}`). `jobs.detected_language` is persisted but does NOT drive any agent output directly — the frontend uses it to trigger the per-job confirmation prompt when it differs from the account's `cv_language`. Every save (or revert) archives the previous content into `prompt_template_versions` and bumps the row's `version` counter — admins can view a side-by-side diff and one-click revert to any prior version. The `_PROMPT_CACHE` is invalidated on every mutation. There are no remaining hardcoded prompts in any agent module.

As of migration `0024_seed_cv_splitter_prompt`, every agent prompt lives in the DB. Migrations `0019` (coach) and `0024` (CV splitter) moved the last two hardcoded prompts into `prompt_templates`; `agents/coach.py` and `agents/cv_splitter.py` now both read via `_prompt(db, kind)` like every other agent. Migrations `0020`-`0023` carry the Phase 1.6 #3 domain-expert rewrites for tailoring, normalizer, assessor, and interview prep — each archives the previous content as a prior version row before overwriting, so admins can revert from `/admin/prompts` if a rewrite degrades quality on real inputs.

### Coach prompt architecture (Phase 1.6 #3, May 2026)

The coach prompt is built around four formal frameworks rather than ad-hoc rules:

- **Persona** — ICF Professional Certified Coach competencies + motivational interviewing + positive psychology. Style: Tim Urban's clarity, Esther Perel's depth, Brené Brown's directness.
- **OARS toolkit** (motivational interviewing) — Open questions, Affirmations, Reflections (must paraphrase or quote the user's actual words), Summaries every 3-4 exchanges.
- **GROW session arc** — Goal → Reality → Options → Will. Each stage has an explicit progression signal; no skipping.
- **Personality data weaving** — top-2 Schwartz PVQ-21 values surfaced as connections in 2-3 reflections; WLCS-16 locus-of-control calibrates agency vs constraint framing without labelling the user.

**Depth signal for synthesis** (replaces the previous 6-10 turn count): the coach is ready to synthesise only when the user has named all three of: ≥1 concrete energiser, ≥1 concrete drain, ≥1 specific constraint. Until then, keep exploring the missing one.

**Synthesis output contract**: every direction's `rationale` field must contain ≥2 verbatim user quotes in double quotation marks; directions without real quote support are dropped. This kills fabricated rationales.

**Per-context synthesis routing (added 2026-05-15).** `coach_synthesize` dispatches by `coach_sessions.context` to the right synthesis prompt template:

| `context` value | Synthesis prompt | `synthesis_kind` written | Output shape |
|---|---|---|---|
| `coach`, `career_base` | `coach_synthesis` | `directions` | `{directions[], achievements_md, positioning_md}` (the original) |
| `offer_decision` | `coach_offer_decision_synthesis` | `offer_decision` | `{kind, value_fit_matrix[], per_offer_risks[], premortem_narratives[], due_diligence_questions[], recommended_lean}` |
| `promotion` | `coach_promotion_synthesis` | `promotion` | `{kind, target_role, capability_gaps[], stakeholder_map[], stretch_projects[], checkpoints_90d[], development_plan_md}` |

The frontend dispatches its synthesis-rendering component on `synthesis_kind`, never sniffs the JSON shape. Per-context prompt addendums (`_CONTEXT_ADDENDUM_KIND` in `coach.py`) load the right system-block instructions for each scenario; addendum + synthesis prompt are co-versioned so framework drift can't happen between turn-time guidance and synthesis-time guidance.

**API-vs-DB allowlist pattern (b1ab650 postmortem lesson).** The DB CHECK constraint on `coach_sessions.context` is **forward-looking** — it covers `'promotion'` even though Phase 2 hasn't shipped, so the next migration doesn't need to re-touch the constraint. The API-level `_ALLOWED_CONTEXTS` set in `backend/app/api/coach.py` is **pinned to fully-implemented contexts** — those with a complete chain (prompt template + synthesis dispatch entry + frontend renderer). When Phase 2 ships, add `'promotion'` to `_ALLOWED_CONTEXTS` atomically with its addendum and renderer. The DB is the floor; the API is the contract.

**Prompt template versioning.** Prompts seeded via migration (e.g. `coach_offer_decision_addendum` in 0045) carry an explicit `version` column. When wording is tightened (e.g. 0046 added an unprompted-quote rule to address a fabrication-guard edge case), the migration uses a `_replace_template` helper that updates the canonical row + inserts a paired `prompt_template_versions` row for audit. Downgrade restores the prior version; the v2 audit row stays (forward-only history). The `/admin/prompts` UI can also edit prompts in place, but version-bumping migrations remain the canonical record.

The SCOPE block (career-related topics only, polite refusal otherwise) is unchanged from Phase 1.6 #1 — the Haiku topic classifier in `agents/topic_classifier.py` is tuned to match it exactly.

## The `call()` wrapper as LLM safety harness

Every LLM call routes through `backend/app/agents/__init__.py::call()`. That function is the single chokepoint where pre-call guards, observability, and failure handling live, so agent modules don't reimplement these per-call.

### What `call()` enforces today

- **Pre-call budget check.** `app.services.budget.check(db, profile_id)` runs before the Anthropic client is even constructed. If the per-profile or global 24-hour spend cap is hit, `BudgetExceeded` raises and no API call happens. API handlers map this to HTTP 429.
- **Explicit timeouts.** Anthropic client uses `httpx.Timeout(connect=10s, read=120s, write=30s, pool=5s)`. No silent indefinite hangs.
- **One retry, then fail.** `APIConnectionError` / `RateLimitError` retries once after a 2s sleep, then raises `LLMError`. Other exception types propagate immediately. No exponential-backoff retry loop — fail fast, surface the issue.
- **Empty-response check.** If the model returns no text blocks, raises `LLMError("Empty response from model")` rather than silently returning `""`.
- **Per-call usage logging.** Every call (success or failure) writes an `llm_usage` row with profile_id, agent name, model, input/output tokens, cost cents, latency_ms, ok flag, and a short request_id. Failures record with `input_tokens=0, output_tokens=0, ok=False` so failure rate is queryable. Logging runs on its own short-lived SQLAlchemy session and swallows DB errors — usage tracking never breaks a working call.
- **Structured log line.** `log.info("llm.call agent=%s profile=%s request_id=%s", ...)` before every attempt — pairs with Sentry breadcrumbs for cross-request tracing.
- **Centralized model + API key resolution.** `_default_model()` (env `LLM_MODEL`, defaults to `claude-opus-4-7`) and `_api_key()` (env `ANTHROPIC_API_KEY`, raises if unset).

### What `call()` does NOT enforce (gap list)

These are deliberate non-goals today, captured here so we know what's missing if/when we tighten the harness:

- **No prompt-injection sanitization** of user-supplied text before concatenation into prompts. Untrusted input (job ad text, user messages in coach, paste-CV blob) is passed to the model as-is. Mitigation today is the topic classifier (`topic_classifier.py`) and the safety classifier (`safety.py`) running as separate Haiku calls — but those bypass `call()` entirely and don't gate the main agent.
- **No output schema validation in `call()` itself.** Individual agents that return JSON (assessor, normalizer, cv_splitter, classifier) validate with Pydantic in their own module after the call returns. If a future agent forgets to validate, `call()` won't catch it. The `_extract_json()` helper exists but is only invoked by callers that explicitly use it.
- **No fallback model chain.** A primary-model failure (after the one retry) raises and the caller decides what to do. No automatic degradation to Haiku, no cached-response fallback, no graceful "we're temporarily unavailable" response.
- **No per-provider circuit breaker.** A flaky upstream produces N failed calls in a row at full retry cost. The budget guard catches catastrophic spend; nothing catches sustained 5xx storms specifically.
- **No PII allowlist.** Single provider (Anthropic), so there's no "this model is allowed to see this data class" check. The check would become meaningful if/when a cheaper provider gets added for non-sensitive workloads (e.g. classification, summarization with redacted input).
- **No structured prompt logging.** `call()` logs that a call happened, not what was sent. Anthropic console + the breadcrumbs in Sentry are the current sources of truth for prompt/response content; there's no first-party trace store. Phase 4 of the agentic-stack assessment (Langfuse / Phoenix) is the planned answer.

### LLM eval harness (opt-in)

A light pytest-based eval harness lives in `backend/tests/evals/`. Hand-curated cases for `safety.check_distress` (low/medium/high distress + crisis_message routing) and `topic_classifier.classify` (on-topic / off-topic / jailbreak) — the two highest-stakes Haiku calls in the product.

These tests hit the real Anthropic API, so they're gated behind `@pytest.mark.eval` and deselected by default (`addopts = "-m 'not eval'"` in `backend/pyproject.toml`). Default CI never burns LLM spend.

To run on demand against a real key:

```bash
cd backend
ANTHROPIC_API_KEY=sk-ant-... pytest -m eval -v
```

Cost is ~$0.003 for a full run (~14 Haiku calls). The `tests/evals/conftest.py` auto-skips with a clear reason when only the placeholder key from the root conftest is present, so accidentally running the suite costs nothing.

Pure-function helpers (e.g. `crisis_message` country routing) live in `tests/agents/test_safety_helpers.py` and run in default CI.

### Adding to the harness

If a new safety check (input sanitization, output schema, fallback chain, etc.) lands, it should land inside `call()` so every agent gets it for free. Resist adding it inside one agent — that's exactly the divergence problem the wrapper exists to prevent.

The `safety.py` and `topic_classifier.py` modules are the two exceptions: they're cheap synchronous Haiku checks that run *before* `call()` is invoked, intentionally outside the wrapper. They're allowed to bypass the budget cap because they're the cap enforcement mechanism for off-topic / unsafe inputs.

**Bypass roster** (frozen — adding a fifth bypass is a conscious decision, not a pattern-match):

| Agent | Model | Why it bypasses `call()` |
|---|---|---|
| `safety.py` | Haiku 4.5 | Pre-flight gate; *is* the budget enforcer — can't be subject to it |
| `topic_classifier.py` | Haiku 4.5 | Pre-flight gate; same reason as `safety.py` |
| `role_summary_restructurer.py` | Haiku 4.5 | Runs from migration backfill where there's no logged-in account context for budget gating |
| `coach_extractor.py` | Sonnet 4.6 | Background trigger on drawer close; the default Opus model + per-account budget gate are the wrong primitives for fire-and-forget extraction |

If a fifth agent wants to bypass, the question to ask is: does its execution context genuinely make the wrapper's primitives wrong (no account, no budget gate, fire-and-forget background work), or is bypassing just convenient? Only the former is acceptable.

## Adding an agent

1. Create `backend/app/agents/my_task.py`
2. Define a function: `async def run(input: MyInput, profile: Profile, db: Session) -> MyOutput`
3. Use the Anthropic client from a shared module (don't instantiate it per-call)
4. Validate structured output with a Pydantic schema
5. Call it from the relevant API route in `app/api/`
6. Add it to the inventory table above

## Cost tracking

Token usage is logged per call. The `budget.py` service tracks cumulative cost per profile and can enforce per-profile spending limits (configurable via platform settings).
