# Data Model

Postgres 16. Schema managed with Alembic. ORM: SQLAlchemy 2.0.

## Entity overview

```
accounts ──< profiles ──< jobs ──< job_events
    │              │
    │         master_cvs
    │         achievement_docs
    │         positioning_docs
    │         linkedin_docs
    │         career_base_docs
    │         personality_results
    │         coach_sessions
    │
prompt_templates (global, editable via admin UI)
  └── prompt_template_versions (immutable archive — every save/revert appends one row)
magic_tokens (auth — linked to accounts)
platform_config (admin settings)
llm_usage (LLM cost tracking)
```

## Tables

### `accounts`
One row per email address. Created on first magic-link request.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `email` | VARCHAR(255) UNIQUE | |
| `interface_language` | VARCHAR(5) NOT NULL DEFAULT `'en'` | ISO 639-1 code. UI + magic-link emails + coach/assessor/interview/cv-splitter responses. Whitelist `{en, it, es, fr}`. Added in 0026 as `preferred_language`, renamed in 0028. |
| `cv_language` | VARCHAR(5) NOT NULL DEFAULT `'en'` | Default language for generated CVs + cover letters. Whitelist `{en, it, es, fr}`. Per-job override via the `target_language` field on the tailor / cover-letter request body. Added in 0028. |
| `created_at` | TIMESTAMPTZ | |

### `magic_tokens`
Single-use tokens for magic-link auth. Expire after 15 minutes.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `account_id` | UUID FK → accounts | CASCADE DELETE |
| `token_hash` | VARCHAR(64) | SHA-256 of raw token — raw token never stored |
| `expires_at` | TIMESTAMPTZ | |
| `used_at` | TIMESTAMPTZ NULL | Set when token is consumed |
| `created_at` | TIMESTAMPTZ | |

### `profiles`
A named workspace within an account. An account can have multiple profiles (e.g. different career focuses).

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `account_id` | UUID FK → accounts | CASCADE DELETE |
| `name` | VARCHAR | Display name |
| `llm_api_key_encrypted` | TEXT | AES-GCM encrypted Anthropic API key |
| `created_at` | TIMESTAMPTZ | |

### `jobs`
One row per tracked job opportunity.

Key columns: `title`, `company`, `location`, `source_url`, `raw_text`, `normalized_json` (JSONB), `status` (enum: `to_assess / applied / interview / offer / rejected`), `fit_score`, `tier`, `energy_rating`, `tailored_cv_md`, `tailored_cv_pdf_path`, `assessment_json` (JSONB), `interview_prep_md`, `cover_letter_md` (NULL until generated, set by `POST /jobs/{id}/cover-letter`), `detected_language` (ISO 639-1 code emitted by the normalizer; NULL on legacy rows; triggers per-job confirmation modal when ≠ `accounts.cv_language`), `notes`, `applied_at`, `rejected_at`.

### `job_events`
Audit trail of status changes and LLM calls on a job.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `job_id` | UUID FK → jobs | |
| `event_type` | VARCHAR | e.g. `status_change`, `assessed`, `tailored` |
| `payload_json` | JSONB | Event-specific data |
| `created_at` | TIMESTAMPTZ | |

### Strategy assets (all linked to `profile_id` with CASCADE DELETE except where noted)

| Table | Purpose |
|-------|---------|
| `career_base_docs` | Full canonical career history (markdown). The source-of-truth document the LLM reads on every agent call. |
| `master_cvs` | Up to 3 user-named slots per profile (slot_1 / slot_2 / slot_3). Each is a master CV variant the user maintains. |
| `achievement_docs` | Structured achievement library (Situation / Action / Impact / reusable bullets) as markdown. |
| `positioning_docs` | One per profile — free-text positioning statement. |
| `linkedin_docs` | One per profile — generated/edited LinkedIn headline + about + experience blurbs. |
| `career_briefs` | One per account (DB-enforced unique index, migration 0065). `content_md` = the 2-page Career Direction Brief markdown; `pdf_path` = WeasyPrint render at `PDF_DIR/{account_id}/brief.pdf`; `composed_at` drives the is_stale banner against career_roles / achievements / positioning_docs / personality_results / closed coach_sessions with synthesis. Lazy-created on first compose. |
| `personality_results` | One row per (profile, test_kind). `scores` is JSONB. Current kinds: `big5`, `riasec`, `schwartz`, `wlcs`. |
| `coach_sessions` | One row per coaching session. `messages` JSONB array (each assistant entry now also carries a `stage` key per migration 0063), `phase` (chat/synthesis), `focus_notes`, `title` (human-readable handle, nullable, seeded from `focus_notes[:60]` per migration 0062), `synthesis` JSONB, `status` (open/closed), `context` (`coach`/`career_base`/`offer_decision`/`promotion`), `synthesis_kind` discriminator, timestamps. |
| `prompt_templates` | **Global** (not per-profile) — editable LLM system prompts per task kind, managed via admin UI. Carries `version INT` bumped on every content change. |
| `prompt_template_versions` | Append-only archive of every prior content for each `prompt_templates` row. Powers diff + one-click revert in `/admin/prompts`. Columns: `template_id` (FK CASCADE), `kind`, `version`, `content`, `created_at`, `created_by_account_id` (nullable). `UNIQUE(template_id, version)`. |
| `feedback` | User feedback submissions from the in-app widget. Columns: `account_id`, optional `profile_id`, `kind` (bug/idea/praise/question), `text`, optional `url`, `user_agent`, `contact_email`, `created_at`. Indexed on `created_at` and `kind`. |

### `platform_config`
Key-value admin settings (e.g. per-profile spending limits, feature flags). Managed via the admin UI.

### `llm_usage`
Per-LLM-call log: agent name, model, input tokens, output tokens, cost cents (computed via `pricing.py`), latency ms, ok flag, request_id, profile_id. Used for admin usage dashboard and per-profile budget enforcement.

### `profiles.intent_path`
Nullable enum (`optimizer` / `searcher`) set during onboarding. Drives adaptive routing on Home (`/home/home-summary`).

## Migration workflow

Migrations live in `backend/alembic/versions/`. Numbered sequentially with a four-digit zero-padded prefix; the current head is recorded in `CLAUDE.md` and bumped post-merge. Recent: `0026_add_language_columns` (initial single `accounts.preferred_language` + `jobs.detected_language`), `0027_normalizer_adds_detected_language` (rewrites the `normalize_ad` prompt to include `detected_language` in its JSON output), `0028_split_account_languages` (renames `accounts.preferred_language` → `accounts.interface_language` and adds `accounts.cv_language VARCHAR(5) NOT NULL DEFAULT 'en'`), `0029_analytics_events` (in-house product-analytics `events` table — schema-mirrored to PostHog's event shape so a future vendor migration is mechanical; one row per discrete user action via `app.services.analytics.track()`), `0030_events_widen_and_index` (widens `events.event` + `events.distinct_id` to VARCHAR(255) and adds the missing `(profile_id, created_at)` index — postmortem follow-up to 0029), `0031_career_roles` (Phase 1.7/Phase A — creates the structured `career_roles` table backing the new CareerBase timeline UI, plus seeds the `career_base_extract` prompt template used by the one-time LLM extraction of legacy `career_base_docs.content_md` into per-role rows), `0032_coach_session_context` (Phase 1.7/Phase B — adds `coach_sessions.context VARCHAR(40) DEFAULT 'coach'` so a session created from the floating coach on CareerBase can carry `context='career_base'` through to the agent layer, and seeds the `coach_career_base_addendum` prompt template appended to the coach system block when context isn't the default), `0033_collapse_profile_to_account` (Phase 1.8 — collapses the Profile entity into Account; one account = one user = one career direction; adds `accounts.{name, avatar, is_admin, subscription_status, intent_answer, intent_path}`, renames `profile_id` -> `account_id` on 14 tables with FK + unique-constraint rebuilds, drops `events.profile_id` and `feedback.profile_id` entirely, renames `platform_config.profile_daily_budget_cents` -> `account_daily_budget_cents`, drops the `profiles` table; destructive, forward-only, no meaningful downgrade), `0034_achievements_structured` (Phase 1.7/Phase C — creates the structured `achievements` table backing the new card-grid UI in StrategyLibrary; columns `id, account_id, role_id (NULL, SET NULL on role delete), title, context, metric, skills text[]`; two indexes `(account_id, created_at)` for the list query and `(role_id)` for per-role lookups; plus seeds the `achievements_extract` prompt template used by the one-time LLM extraction of legacy `achievement_docs.content_md` into per-item rows), `0035_linkedin_structured` (Phase 1.7/Phase D — creates `linkedin_profiles` with `headline VARCHAR(220) / about TEXT / top_skills TEXT[] / featured_md TEXT`; unique `account_id` since it's a singleton per account; plus seeds the `linkedin_extract` prompt template used by the one-time conversion of legacy `linkedin_docs.content_md` into structured fields. Experience is intentionally *not* stored — it derives from `career_roles`), `0036_master_cv_configurator` (Phase 1.7/Phase E slice 1 — extends `master_cvs` with 4 configuration columns: `role_ids UUID[]`, `achievement_ids_by_role JSONB`, `target_audience VARCHAR(500)`, `positioning_override TEXT`; seeds the `cv_composer` prompt template. `content_md` stays as the cached LLM output read by tailoring/cover_letter/_strategy_context unchanged), `0037_drop_career_role_achievements_jsonb` (Phase 1.7/Phase E slice 5 — drops `career_roles.achievements` JSONB; Phase A built it as a stop-gap before Phase C's structured Achievement table. Backfills any non-empty inline JSONB rows into the structured `achievements` table before dropping the column), `0038_drop_account_avatar` (drops `accounts.avatar` — see 13-decisions.md for rationale), `0039_home_redesign_data` (adds `mood_logs`, `weekly_reflections`, `accounts.last_home_at` for the home page momentum/motivation/mood redesign), `0040_role_summary_bullets` (adds `career_roles.summary_bullets ARRAY(String)` — derived bullet projection of the prose summary, populated by the `role_summary_restructurer` Haiku agent on save; backfills existing roles in the migration body), `0041_coach_extraction_proposals` (Phase 1 of coach-driven enrichment — creates `coach_extraction_proposals` (Add/Refine/Remove proposals from the coach extractor agent, status pending→accepted|rejected|expired) and adds `career_roles.user_edited_at` so the extractor can demote Refine/Remove on recently-edited fields to soft suggestions; backfills `user_edited_at = updated_at` on existing rows. Caveat: roles synthesised by the CV-import flow will have `user_edited_at` ≈ import time, so a coach session within 1h of import will see all Refine/Remove proposals demoted to soft suggestions on those roles. Acceptable: proposals still surface, just with the dashed-border styling. The alternative — backfilling to a sentinel past timestamp — would carry no real signal at all), `0042_job_doc_paths` (adds three nullable Text columns to `jobs`: `tailored_cv_docx_path`, `cover_letter_pdf_path`, `cover_letter_docx_path` — backing the PDF + DOCX download buttons in the job detail view; existing `tailored_cv_pdf_path` covers CV PDF), `0043_strategy_user_edited_at` (Phase 2 of coach-driven enrichment — adds `achievements.user_edited_at` and `positioning_docs.user_edited_at` so the coach extractor can demote Refine/Remove proposals on recently-edited rows to soft suggestions, mirroring the role pattern from 0041; backfilled to `updated_at` on existing rows), `0044_job_events_compound_index` (adds `(job_id, event_type, created_at)` compound index on `job_events` to back the home-summary interview-win query introduced in commit `181a846`. Event tables grow faster than entity tables and the query patterns are predictable from day one — index up-front instead of waiting for the regression), `0045_coach_session_constraints` (foundation for coach scenarios beyond find-a-direction — adds CHECK on `coach_sessions.context` (`'coach' | 'career_base' | 'offer_decision' | 'promotion'`) so accidental inserts of unknown contexts fail loud; adds `coach_sessions.synthesis_kind VARCHAR(40) NULL` discriminating the synthesis JSONB shape (`'directions'` for the original flow, `'offer_decision'` for Phase 1, `'promotion'` for queued Phase 2); seeds `coach_offer_decision_addendum` + `coach_offer_decision_synthesis` prompt templates. Backfills `synthesis_kind = 'directions'` for existing rows), `0046_offer_decision_addendum_v2` (postmortem follow-up — tightens the offer-decision addendum's quote-integrity rule so user "echoes" of the model's question don't count toward the ≥2-verbatim-quotes synthesis fabrication guard; bumps `coach_offer_decision_addendum` to version 2 with an audit row in `prompt_template_versions`), `0047_promotion_coach_seed` (Phase 2 of coach scenarios — seeds `coach_promotion_addendum` + `coach_promotion_synthesis` prompt templates for promotion / growth-in-place coaching. The DB CHECK on `coach_sessions.context` already accepted `'promotion'` from 0045; this migration is prompts-only. The API allowlist update for `'promotion'` lands in the same commit per the API-vs-DB pattern), `0048_coach_system_v2_guards` (coverage-audit follow-up — bumps the base `coach_system` prompt to v2 with three behavioural guards: factual-claim refusal (salary / market / legal / immigration / company rumours), harassment / discrimination soft-escalation, CV / narrative honesty. Mirrors the version-bumping pattern from 0046; v1 stays in `prompt_template_versions` for audit. No schema change), `0049_coach_system_v3_polish` (postmortem follow-up — bumps `coach_system` to v3 polishing two non-blocking review notes from v2: FACTUAL CLAIMS now reads "Levels.fyi / Glassdoor / Payscale or the user's local equivalent" given EN+IT+ES+FR i18n, and the CV-honesty positive example was swapped from an employer-blaming framing to a self-owned one ("I was let go after six months — in retrospect the role wasn't the right fit for either side") plus an explicit rule defaulting to user-owned framings. Same migration ships the fix for the `_replace_template` audit-row collision risk: the versions INSERT now uses `ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING`, so any future caller downgrading past a version originally seeded by a different migration no longer hits the UNIQUE error). More recent: `0050_master_cvs_composed_at` (Phase 1.7 T2a — nullable `composed_at TIMESTAMPTZ` on `master_cvs` for staleness detection), `0051_master_cv_linkedin_primary` + `0052_seed_linkedin_prompt` (final hardcoded LinkedIn prompt migrated to `prompt_templates`), `0053_prompt_template_model` (adds `prompt_templates.model VARCHAR(40) NULL` so admin-edited prompts can pin a specific model), `0054_data_envelope_anchor` (Round 1 pre-launch — same data-envelope anchor in slot 0 of every agent prompt; covers 9 prompt rows), `0055_cv_composer_v2_hardening` (Round 1 pre-launch — bumps `cv_composer` v2 with title-inflation / responsibility-synthesis / cross-role-bullet-merging prohibitions + bias-free framing block), `0056_api_write_flags` (Round 1 #2 — new `api_write_flags` table for the second injection-defence gate at the API write boundary), `0057_lower_interview_prep_thinking` + `0058_lower_sync_agent_thinking` + `0059_revert_thinking_effort_to_medium` (the medium → low → medium round-trip on the four user-facing sync agents after the A/B harness flagged quality regression at low), `0060_job_assessment_lifecycle` (4 new columns + partial index + backfill for the auto-fire assessment ship), `0061_assessment_status_idle` (adds the `'idle'` sentinel disambiguating "never-run" from "queued"; also documents the constraint-widening-then-data-mutation ordering rule), `0062_coach_session_title` (Phase 1.6.v backend — nullable `coach_sessions.title TEXT` so the chat header shows a meaningful handle seeded from `focus_notes[:60]` at session create, with the i18n "Untitled session" fallback for pre-existing rows), `0063_coach_system_v4_stage_sentinel` (Phase 1.6.v backend — bumps `coach_system` to v4 appending one instruction that asks the LLM to end every assistant turn with `<<stage:goal|reality|options|will|other>>`; the API parses and strips the sentinel before display and persists the parsed value on the message JSONB entry so the frontend can light up a Goal → Reality → Options → Will progress strip without a second LLM call; `other` is the explicit escape hatch for crisis/scope-refusal/factual-deferral turns; v3 retained in `prompt_template_versions` for one-click revert via `/admin/prompts`), `0064_coach_proposal_source` (Phase 1.6.v fix-up — same-arc code-review follow-up to 0062/0063; adds `coach_extraction_proposals.source VARCHAR(20) NOT NULL DEFAULT 'extractor'` discriminating extractor-generated proposals from user-saved insights, a CHECK constraint enforcing `source IN ('extractor', 'user_saved')`, and a partial UNIQUE INDEX `uq_coach_extraction_user_saved_pending` on `(coach_session_id, source_message_index, target_table) WHERE status='pending' AND source='user_saved'` for save-insight idempotency. The `extract_proposals` sweep DELETE now filters `AND source='extractor'` so user-saved insights survive re-extraction), `0065_career_briefs` (Phase 1.6.b — the "one signature artefact" P1 from the May 16 audit. New table `career_briefs(id, account_id, content_md, pdf_path, composed_at, created_at, updated_at)` with a unique index on `account_id` enforcing one-row-per-account; seeds the `career_brief_compose` prompt template at version 1. Powers the 2-page positioning artefact synthesising Career Base + roles + achievements + positioning + personality + the latest closed coach-session synthesis. `composed_at` drives the same is_stale banner pattern as master CVs, extended to also scan `personality_results.taken_at` and closed `coach_sessions.synthesis IS NOT NULL` — both are unique brief dependencies), `0066_career_brief_pin_sonnet` (post-ship cost-fix on 0065 — UPDATE pins `prompt_templates.model='claude-sonnet-4-6'` for `career_brief_compose` so it stops falling through to the Opus 4.7 env default; idempotent `WHERE model IS NULL`), `0067_coach_memory` (Phase 1.6 session-to-session coach memory — new `coach_memory(id, account_id, context, digest_md, source_session_ids JSONB, token_estimate, created_at, updated_at)` table with a UNIQUE composite index on `(account_id, context)` holding one rolling LLM-distilled digest per context. Compaction fires inline on `POST /coach/sessions/{id}/close` via the new `coach_memory_compact` Haiku prompt (pinned in the seed, not NULL — avoids the 0065→0066 regression). The digest is injected into every coach turn as a separate cached system block AFTER the strategy block in `agents.coach._build_system` — NOT inside `_strategy_context`, because the strategy block is context-independent by contract), `0068_normalize_ad_v4_audit` (Phase 1.6.d round-2 audit — bumps `normalize_ad` to v4 closing ten production-driven gaps additively with no schema changes: no-header JD mood-classification, hourly/daily/equity comp → null, dual-role / banded title handling, region-only locations as a mechanical `remote_policy="remote"` exception to the anti-inference rule, `detected_language` heuristic fixed to ignore English boilerplate footers, output contract hardened against fences/smart-quotes/trailing-commas/comments, agency-vs-hiring-company exclusion, internship/contractor/part-time/fixed-term as valid seniority literals, named-five-downstream-consumers production-context paragraph, sidebar/footer comp scan. Archive-then-bump pattern from 0027 with the 0049 ON CONFLICT idempotency fix; the post-postmortem rewrite at commit `3f33226` pinned source/target versions to named constants `_V3=3` / `_V4=4` with three guard cases preventing silent admin-edit overwrite, making the migration safely re-runnable and the pattern templated for the remaining Phase 1.6.d audits), `0069_assessment_v3_audit` (Phase 1.6.d audit #2 — bumps `assessment` from v2 to v3 closing ten production-driven gaps additively with no Pydantic schema changes: `quote`-vs-`talking_point` field-confusion drift defended with worked-example pair; regulated/niche severity override flips "3-of-5-years" to `blocker` for FDA/GxP/SOX/PCI-DSS/TS-SCI/Solidity/etc. domains; rationale required ≥3 sentences naming JD requirements + candidate strengths + dominant blocker, written for auto-fire's delayed-read context; new tier-B energy-flagged sub-case for all-strong-technical + `energy_alignment=low` preserves candidate agency; `stretch` tightened; hidden_signals taxonomy adds 4 phrasing groups; mood-as-corroboration-only rule prevents volatile mood from shifting tier letters; `recommended_cv_slot` tiebreaker (strong→moderate→fewer-weak→title-similarity); output contract hardened to match normalize_ad v4; coverage rule eliminates silent JD-requirement omissions. Migration uses the same named-version-constants three-guard pattern as 0068. Post-postmortem of 9f08865: both 0068 and 0069 rewritten at commit 48de978 to use content-based admin-edit detection instead of version-number guards — fresh installs short-circuit on content-match without bumping the version field, so the strict version-number guards would have hard-crashed `alembic upgrade head` on every new deployment), `0070_interview_prep_v3_audit` (Phase 1.6.d audit #3 — bumps `interview_prep` from v2 to v3 closing eight production-driven gaps additively while preserving the implicit five-H2 output contract: how-to-read-the-assessment preamble for v3 rationale; severity-branched concerns (soft/moderate keep mitigation, blocker produces no-mitigation honest-framing block + a should-you-take-this-interview callout for hiring-committee-mechanical regulated domains); energy-flagged tier-B addendum adding day-to-day-rhythm probes when rationale names energy_alignment; hidden_signals worked examples expanded 3→13 to cover all v3 assessor categories; STAR worked-example pair preventing team-attribution drift; explicit length budget under post-0057 max_tokens=6000; skim-readability bold-lead rules; renderer-safety H2/H3 only. Migration uses the same content-based-guard pattern as 0068+0069. No call-site changes; interview.py untouched. Behaviour-shifting change: regulated-domain blockers now produce honest-disqualification framing instead of bridging mitigation), `0071_cv_splitter_v2_audit` (Phase 1.6.d audit #4 — **closes Phase 1.6.d** — bumps `cv_splitter` from v1 to v2 closing ten production-driven gaps additively while preserving the call-site-defined schema invariant (`{"variants": [{title, content_md}]}` top-level, per-variant fields unchanged): modal-distribution anchor + 18-month decision rubric (kills the 3-variant drift); CORRECT/INCORRECT fabrication-test exemplar; anti-padding rule for the generous 12k max_tokens ceiling; title disambiguation via em-dash qualifier when 2-4-word titles would collide; strongest-first ordering rule keyed to experience density; tone calibration matching source CV's register (no corporate-marketing prose); hardened output contract carry-forward from audits #1+#2; consequence anchor at top of prompt; anti-RIASEC-drift rule against seniority/title splits; configurator-readiness norm with bold employer-role line so `role_summary_restructurer` can extract roles trivially. Migration uses the same content-based-guard pattern as 0068+0069+0070; no call-site changes. **Phase 1.6.d closes** — all four non-coach DB-stored agent prompts now domain-expert-audited and bumped via the templated content-based-guard pattern. Seed.py / version-field-drift cleanup remains a queued follow-on ship).

A pre-cloud-move migration is planned (indexes, CASCADE fixes, coach_messages child table) — see `docs/12-cloud-migration-checklist.md`.

```bash
# Create a new migration after changing a model
cd backend
alembic revision --autogenerate -m "describe_what_changed"

# Apply migrations
alembic upgrade head

# Roll back one step
alembic downgrade -1
```

In Docker, the `migrate` service runs `alembic upgrade head` on every `docker compose up` and exits. The `api` service depends on `migrate` completing successfully.

## Adding a table

1. Create or update a model file in `backend/app/models/`
2. Import the model in `backend/alembic/env.py` (so autogenerate detects it)
3. Run `alembic revision --autogenerate -m "add_my_table"`
4. Review the generated migration — autogenerate misses some things (indexes, constraints, enums)
5. Run `alembic upgrade head` to apply locally
