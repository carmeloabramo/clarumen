# Roadmap

## Phase 0 — Foundation (complete)

Infrastructure, auth, and core data model. Nothing visible to end users yet.

- [x] Docker-compose stack: `api`, `web`, `db`, `migrate`
- [x] FastAPI skeleton, Alembic migrations (0001–0014)
- [x] Profile-based data isolation
- [x] AES-GCM encryption for Anthropic API keys at rest
- [x] Magic-link email authentication (Resend)
- [x] Two-cookie session model (account + profile)
- [x] HTTPS auto-detection for cookie `Secure` flag
- [x] TrueNAS / NAS deployment configs
- [x] Cloudflare DNS + proxy setup
- [x] CI: GitHub Actions builds and pushes images to GHCR on push to `main`

## Phase 1 — UX + Rebrand (complete)

Improve the user-facing experience and align the product with the Clarumen identity.

- [x] Rename "Job Applier" → "Clarumen" throughout the codebase and UI
  - GitHub repo, GHCR images, NAS deployment, domain (clarumen.example.com) — complete
  - Package metadata (`pyproject.toml`, `package.json`), mailer From header, export filename — complete
  - DB rename `jobapplier` → `clarumen` (user + database name) — complete (dump + restore on TrueNAS, old volume kept as backup at `/mnt/tank/appdata/job-applier/postgres`)
- [x] Redesign onboarding flow (first interaction: open question, not CV upload)
- [x] Optimizer vs Searcher routing on onboarding
- [x] UI polish: brand design system (teal palette, consistent tokens across all pages)
  - `tailwind.config.js` brand scale, Login wordmark, active nav, focus rings, all CTAs
  - Onboarding: fade transitions, explicit classify-failure fallback message
- [x] Billing page (pricing card, feature list, status pill, FAQ — mailto CTA; Stripe in Phase 2)
- [x] Marketing landing page (`/`) with hero, Optimizer/Searcher problem framing, how-it-works, pricing, FAQ
  - `/login` and `/signup` as separate routes (same magic-link flow, tailored copy)
  - `src/content/marketing.ts` shared source for features and FAQ (Landing + Billing stay in sync)
- [x] User home (`/home`) — adaptive dashboard replacing `/board` as post-auth landing
  - Greeting strip with intent path pill (Optimizer / Searcher)
  - Next-action hero card computed from state: career base, open coach session, intent path, jobs count
  - Status grid (Career Base, master CVs, jobs tracked, Tier A count) + recent activity feed
  - Backend `GET /profiles/me/home-summary` endpoint (single fetch, no new schema)
  - **Superseded 2026-05-14** by the momentum/motivation/mood redesign — see `docs/13-decisions.md`. The page now adds daily mood check-in, "since last visit" delta, "wins this week" panel, and a weekend weekly reflection. Migration `0039_home_redesign_data` adds `mood_logs`, `weekly_reflections`, and `accounts.last_home_at`.
- [x] Improved career coach UX (session persistence, resume after refresh, typing indicator)
- [x] Customer-facing in-app help — **shipped May 14, 2026** (commits `1e7b156` + `7d5367b` + `98d7ad6` ADR). New `/help` page organised by feature (Career Base, Strategy Library, Coach, Personality, Board, Home, Settings) with an intro card and a Feedback escape hatch in the footer. Linked from the account dropdown alongside Settings and Billing. First-visit welcome banner on `/home` (dismissed via `localStorage.clarumen_welcome_dismissed_at` — fresh device sees it once by design). i18n: new `help.*` namespace + `home.welcome.*` + `layout.help` in en/it/es/fr (mechanical translations; native-speaker review carries over from the prior i18n postmortems). Tours and contextual `?` icons explicitly rejected — see `docs/13-decisions.md` for the rationale.

## Phase 1.5 — Visual lift + product analytics (near-term)

Before opening the password gate.

- [x] Visual refresh with shadcn/ui — 19 primitives installed; every page converted (Layout, Home, CareerCoach, CareerBase, PersonalityTests, StrategyLibrary, KanbanBoard, JobDetail + sub-views, Settings, Onboarding, Login, VerifyMagicLink, ProfilePicker, CreateProfile, Landing, Billing, PasswordGate, all 5 admin pages). Brand teal mapped to CSS variables. Dark mode wired via next-themes (light/dark/system toggle in header). MDEditor + TipTap follow theme. Old Toast.tsx replaced by sonner.
- [ ] Tremor for dashboard surfaces (KPI cards, charts) — optional; current shadcn Card-based KPIs already look polished. Add when biweekly review dashboard (Phase 2) ships. The 14-day mood sparkline on `/home` is currently hand-rolled SVG (Tremor not needed for a single 90×28 sparkline).
- [x] Product analytics — **in-house v1 shipped May 2026**. Schema-mirrored to PostHog's event shape (event / distinct_id / account_id / profile_id / properties jsonb / created_at) so a future cutover is mechanical. Migrations `0029_analytics_events` + `0030_events_widen_and_index`. `app.services.analytics.track()` fire-and-forget helper instrumented at 9 backend choke points: `signup_completed`, `login_completed`, `profile_created`, `job_created`, `job_assessed`, `job_tailored`, `cover_letter_generated`, `coach_message_sent`, `feedback_submitted`. Admin surface at `/admin/analytics` shows weekly-cohort funnel (signup → profile → job → assessment → coach → return visit) + top events + recent feed. **Deferred to v1.1**: anonymous landing-page tracking (`clarumen_did` cookie + unauth `/events/anon` route + `identified` event linking the anonymous distinct_id to the new account at signup). PostHog Cloud EU revisited if/when growth justifies the license cost — until then the in-house store owns the data outright.
- [ ] Revenue analytics: rely on Stripe's built-in dashboard (MRR, churn, ARPU) once billing ships in Phase 2
- [ ] Multi-language support (EN + IT + ES + FR) via `react-i18next` — **Phase A backend shipped May 13, 2026; Phase B frontend pending.**
  - Two account-level language preferences (split in migration 0028 from a single `preferred_language`):
    - `accounts.interface_language` — UI + coach + magic-link email + personal-artefact agents (assessor, interview prep, cv splitter). Selected at signup, editable in Settings.
    - `accounts.cv_language` — default language for generated CVs + cover letters. Defaults to `'en'` (business default); editable.
  - Magic-link emails translated EN/IT/ES/FR (inline switch in `backend/app/services/mailer.py`).
  - LLM agents append a per-call language directive that preserves JSON keys, enum values, slot identifiers, and proper nouns while translating user-facing content.
  - `jobs.detected_language` auto-detected by the normalizer (migration 0027). Does NOT drive output directly — used to trigger a per-job confirmation modal in `TailoringView` / `CoverLetterView` when the JD's language differs from the user's `cv_language`. Master CV is never auto-translated.
  - Phase B (frontend) **substantially shipped**: `react-i18next` installed; i18n bootstrap in `frontend/src/i18n/`; `i18next.d.ts` provides compile-time key validation; `LANGUAGE_LABELS` covers UI + JD-only codes; `useAccount` hook (`frontend/src/hooks/useAccount.ts`) caches `/auth/me` across the app with `invalidateAccount` for post-PATCH refresh. Signup form (`Login.tsx`) collects + posts `interface_language` + `cv_language` (language flip deferred until after POST success); Settings page has a Language section with PATCH `/auth/me` + live `i18n.changeLanguage` + cache invalidation. Per-job confirmation modal (`LanguageConfirmDialog`) wired into `TailoringView` + `CoverLetterView`. Locales `en/it/es/fr.json` cover ~200 keys across common, layout, auth (signup/login/verify/profilePicker/createProfile), settings, onboarding, home, jobs (board/detail/languageConfirm), feedback namespaces.
  - **Phase B complete.** All non-admin user-facing surfaces extracted. Pages: Layout, Login (+ signup variant), Settings, VerifyMagicLink, ProfilePicker, CreateProfile, Onboarding, Home, JobDetail, KanbanBoard, Landing, CareerBase, CareerCoach, Billing, StrategyLibrary, PersonalityTests (UI chrome only — IPIP/Schwartz/Spector/RIASEC instrument items + scales + dimension labels stay English to preserve psychometric integrity). Components: AssessmentView, InterviewPrepView, CoverLetterView, FeedbackDialog, TailoringView, AddJobModal, DeleteProfileModal, MarkdownField, ThemeToggle, PasswordGate, LanguageConfirmDialog. `src/content/marketing.ts` deleted (FEATURES + FAQ now in `landing.features` / `landing.faq.items`). Admin pages stay English-only by design.
  - Type-safety patterns established across the extractions: (a) scalar keys auto-validated via `i18next.d.ts` augmentation; (b) dynamic keys use `Record<Enum, TranslationKey>` map, not template literals (KanbanBoard postmortem); (c) `returnObjects: true` consumers wrap in `Array.isArray` guards (Landing postmortem). Worth documenting in `docs/04-frontend.md`.
  - Pending before opening the language switcher to non-EN users: (i) founder IT spot-check across all extracted pages; (ii) consider whether validated translations of the psychometric instruments are worth sourcing (separate scope).

## Phase 1.9 — Coach scenarios (May 15, 2026)

The original coach was built around finding a new career direction. Two real user scenarios sit outside that frame:

1. **Multi-offer decision support** — user has 2+ offers, needs to choose. Coach helps with value-fit scoring (Schwartz mapping), WRAP framework (widen, reality-test, attain distance via pre-mortem, prepare to be wrong), regret minimisation, prospect-theory bias awareness. Synthesis output is a decision-support artefact: value-fit matrix, per-offer risks, pre-mortem narratives, due-diligence questions, recommended lean (with mandatory verbatim user quotes).
2. **Promotion / growth-in-place** (Phase 2 — queued) — user is staying, wants to grow. Coach uses development-coaching modality (ICF "Facilitates Client Growth", Dweck growth-mindset, Goldsmith feed-forward, stakeholder mapping). Synthesis output is a development plan, not CV variants.

**Foundation + Phase 1 (Offer decision) shipped May 15, 2026.** Migration `0045_coach_session_constraints` adds CHECK on `coach_sessions.context`, `synthesis_kind` discriminator column, and seeds the offer-decision prompts (`coach_offer_decision_addendum`, `coach_offer_decision_synthesis`). `_strategy_context` injects the user's current `status='offer'` jobs as a system block when ≥2 offers exist (cache-key-stable for accounts not in the scenario). `coach_synthesize` becomes context-aware. Frontend: new `<OfferDecisionView>` page at `/decide-offer`, `<OfferComparisonTable>` for side-by-side comparison, `<OfferDecisionSynthesisView>` rendering the new synthesis JSON shape. Auto-trigger banner on `/board` when ≥2 offers present (dismissible per count via localStorage). Coach extractor early-returns `[]` for offer_decision sessions (no field-level edits to apply).

**Phase 2 (Promotion) shipped May 15, 2026.** Migration `0047_promotion_coach_seed` seeds `coach_promotion_addendum` + `coach_promotion_synthesis` prompts. `'promotion'` re-added atomically across `_ALLOWED_CONTEXTS` (api/coach.py), `_CONTEXT_ADDENDUM_KIND` + `_SYNTHESIS_KIND_BY_CONTEXT` (agents/coach.py), and `_SYNTHESIS_KIND_FALLBACK` (api/coach.py) per the b1ab650 API-vs-DB allowlist pattern. `_strategy_context` injects a `## Current role (development target)` block when the user has a role with `end_date IS NULL` (cache-key-stable for accounts without a current role). Coach extractor runs normally for promotion sessions — a development conversation produces achievement / role-bullet / positioning proposals naturally, which surface in `CoachProposalsReview` after synthesis. Frontend: `/grow-here` page (`<PromotionCoachView>`) with `<CurrentRoleSummary>` + `<CoachChat context='promotion'>` + `<DevelopmentPlanView>` rendering the new synthesis JSON shape (target role, capability gaps with current/gap evidence, stakeholder map grouped by role, stretch projects with visibility chips, 90-day checkpoint timeline, copy-friendly markdown plan). Entry point: nudge card above the current role on `/career-base`, dismissible per role via localStorage (re-appears for a different current role if the user changes jobs). See `docs/05-agents.md` "API-vs-DB allowlist pattern" for the rationale on why all four tables update atomically.

## Phase 1.6.x — Job detail UX batch (May 15, 2026)

Six-item ship hardening the job detail page (`/jobs/{id}`):
- Tab order: Structured moved before Raw (raw is the fallback; structured is what users scan).
- Cover letter PDF + DOCX downloads (previously markdown-only).
- Tailored CV DOCX download alongside the existing PDF.
- Filename convention `{candidate_slug}_{CV|cover_letter}_{company_slug}.{pdf|docx}` set via `Content-Disposition` on all four endpoints — recruiters can spot the file in their inbox.
- "Energy rating" → "Interest" (label-only; column stays `energy_rating`).
- Notes textarea gets a multi-line placeholder with concrete examples.
- Source URL renders as "Original job ad ↗" hyperlink instead of the raw URL.

New backend endpoints: `POST /jobs/{id}/cv/render` (unified PDF/DOCX), `POST /jobs/{id}/cover-letter/render`, `GET /jobs/{id}/cv.docx`, `GET /jobs/{id}/cover-letter.{pdf,docx}`. Existing `/render-pdf` kept as a shim for one release.

Migration `0042_job_doc_paths` adds three nullable Text columns. `pypandoc` added to deps; `pandoc` becomes a system dependency on the backend image (see `docs/07-deployment.md`). Native-speaker IT/ES/FR review of new copy queued.

## Phase 1.6.y — Four-lens audit ship: Career Base + Strategy Library + Personality (May 16, 2026)

Six-item ship synthesising the UX / career-coach / psychology / engineering audit of Career Base + Strategy Library + Personality Tests. Closed in three commits across the day:

- **T1b — Personality test copy → i18n with narrative interpretations** (commit `598b32b`). Hardcoded test names, descriptions, dimension labels, and result interpretations moved out of `PersonalityTests.tsx` into `personalityTests.tests.{big5,riasec,schwartz,wlcs}.*` in en/it/es/fr (IT/ES/FR machine-translated, queued for native review). Per the psychology lens: leads with value-to-user, drops instrument acronyms (IPIP, PVQ-21, WLCS, RIASEC) from user-facing copy, normalises anxiety on time/format, adds 2-sentence narrative interpretations per dimension per band (high/mid/low) so users no longer see bare percentages. Dimension labels rewritten in plain language (e.g. Neuroticism → "Emotional sensitivity"). Dynamic-key i18n lookup uses single-literal `as const` cast per the codebase convention. Postmortem follow-up (`9c3c351`): WLCS dimension label moved from "External locus of control" to "How much your outcomes feel within your control" + locale equivalents, matching the plain-language pattern; replaced `window.confirm()` reset flow with shadcn `AlertDialog`.

- **T2a backend — Master CV staleness detection** (commit `83821f0`). Migration `0050_master_cvs_composed_at` adds nullable `composed_at TIMESTAMPTZ` to `master_cvs`. `compose_master_cv` writes the timestamp on persist. `GET /strategy/master-cvs` returns a derived `is_stale` boolean — true when `composed_at IS NULL` (after first compose) or any related `career_roles` / `achievements` / `positioning_docs` row has `updated_at > composed_at`. Postmortem follow-up (`9c3c351`): every `created_at` / `updated_at` / `taken_at` / `user_edited_at` / `composed_at` ORM declaration across `strategy.py` + `career_role.py` + `achievement.py` now carries explicit `DateTime(timezone=True)` — fixes a latent migration vs ORM drift that worked at runtime via psycopg's TIMESTAMPTZ handling but would have emitted destructive diffs on Alembic autogenerate. Also tightened positioning staleness query to column-level `select(PositioningDoc.updated_at)`.

- **T1a + T1c + T1d + T2a-fe + T2b — Career Base + Strategy Library polish** (commit `35accad`). The remaining five items shipped together:
  - **T1a — Achievements on RoleCard.** Each role card in CareerBase now shows a collapsed "Linked achievements (N)" expander revealing up to 3 mini-rows (title + metric italic). Empty roles show "No achievements yet · Add one →".
  - **T1c — Master CV editor lock + revert.** Composed CVs now render read-only by default via a new shared `MarkdownView` component (react-markdown + Tailwind `prose`). Explicit "Edit raw (advanced)" toggle unlocks the editor; "Revert to last generated" opens an `AlertDialog` and re-runs compose against the saved configuration (`role_ids`, `achievement_ids_by_role`, `target_audience`, `positioning_override` are preserved on the row, so it's idempotent modulo LLM nondeterminism — chose the no-snapshot path).
  - **T1d — Bidirectional role↔achievement linking.** From a RoleCard, the View-all link routes to `/strategy?tab=achievements&roleId=X&role=TITLE`; the Achievements tab reads `roleId` from `useSearchParams`, filters the grid, and shows a "Filtered by role: X · Clear filter" banner. AchievementCard gets a "View in role →" link when `role_id` is set, routing back to `/career-base?roleId=X`. RoleCard reads `roleId` on mount, scrolls into view, and applies a 2-second ring highlight. StrategyLibrary tab state now reads from `?tab=...` on initial mount (was hard-coded to "cvs").
  - **T2a-fe — Staleness banner.** Yellow alert above each composed slot when `cv.is_stale` is true, with a Recompose button wired to the existing compose call.
  - **T2b — Positioning render-by-default + "Get draft from coach".** Positioning tab now renders the markdown read-only by default with an Edit toggle. New `GET /coach/sessions/latest-closed-synthesis?kind=directions` returns the most recent closed coach session's synthesis JSONB (no new ORM column, no migration — `CoachSession.synthesis` already holds `{ directions, achievements_md, positioning_md }`). The "Get draft from coach" button surfaces the latest `positioning_md` in a `Dialog` with Replace / Append / Cancel. 404 produces a polite toast and doesn't crash.

New deps: `react-markdown` added explicitly to `frontend/package.json` (was previously available transitively via `@uiw/react-markdown-preview`). New shared component `frontend/src/components/MarkdownView.tsx` (~15 LOC). ~20 new i18n keys per locale across `careerBase.roleCard.*`, `strategyLibrary.masterCvs.*`, `strategyLibrary.achievements.*`, `strategyLibrary.positioning.*` (IT/ES/FR machine-translated, queued for native review).

- **Tier 3 #1 — Coach-driven master CV configuration** (commit `2c85d2f`). The coach now proposes per-slot master CV configurations (`role_ids` + `achievement_ids_by_role`) as `coach_extraction_proposals` rows, reviewed and accepted in the existing review sheet. The user keeps slot title + `target_audience` ownership. No migration, no new endpoint — `coach_extraction_proposals` is schema-generic (`target_table` is a free string discriminator, `proposed_value` holds JSON), so the new fourth surface (`master_cvs`, refine-only) fits the existing columns. Extractor's user prompt enriched with a "Current master CV slots" section; new `_clean_master_cv_proposal` validates UUIDs / variant match / role-subset / per-role achievement linkage before persisting. Accept handler reuses `_validate_cv_configuration` from `api/strategy` and nulls `composed_at` so the existing yellow staleness banner flags the slot — the user explicitly Recomposes to apply the new config to `content_md`. Empty-slot nudge in the MasterCVs configurator routes to `/coach?hint=cv_configure`, which CareerCoach reads on mount to seed the focus-notes textarea with a topic-opening prompt.

- **Tier 3 #3 — Achievement dedup discipline in the extractor prompt** (commit `b39ffe2`). Pure prompt edit on `_SYSTEM` in `coach_extractor.py`. Before emitting an `add` for an achievement, the extractor now scans the user's existing achievements list for semantic overlap (same project / launch / problem / metric domain) and either: emits `add` with a rationale that names the distinction ("kept distinct from <id> because Y"); emits `refine` against the existing achievement_id when the new framing is just a clearer version; or emits nothing when the conversation only restated an existing achievement. Never blocks on uncertainty — prefers add-with-rationale over silently dropping. No code logic, no validators, no DB-level dedup, no UI gate, no migration. The audit explicitly rejected an intake gate: different angles on the same project (latency win vs observability win on the same database refactor) are intentional, not duplicates, and forcing a merge would erase legitimate signal.

- **Tier 3 #2 — LinkedIn primary-direction picker** (commit `a2aa3fc`). Closes the last Tier 3 item; **audit fully shipped after this**. The audit flagged that 3 simultaneous LinkedIn variants — one per CV slot — would dilute both LinkedIn's keyword-specific search and recruiter narrative consistency; a senior engineer typically maintains 3 CV variants but only one LinkedIn profile, leaning toward their current target. Migration `0051_master_cv_linkedin_primary` adds `master_cvs.is_linkedin_primary BOOLEAN NOT NULL DEFAULT FALSE` + a Postgres partial unique index (`uq_master_cv_linkedin_primary_per_account`) enforcing at-most-one-TRUE-per-account at the DB layer. No backfill — every existing row starts FALSE, the LinkedInTab nudges the user to pick one; avoids silently changing LinkedIn generation output for existing users post-deploy. New `POST /strategy/master-cvs/{slot}/set-linkedin-primary` does an atomic demote-then-promote in one transaction (the partial unique index is the safety net; explicit demote-first gives the user a "switch primary" UX rather than a 409). Mirror `unset-linkedin-primary` clears the flag. The LinkedIn agent looks up the primary slot via `is_linkedin_primary=TRUE` filter and, when one is set, prepends a distinguished "Primary CV direction" block (the slot's composed `content_md`) to the strategy context; `LINKEDIN_SYSTEM` gets a new paragraph telling the model to lean on this block for headline / about / top_skills while treating the rest as supporting evidence. No primary set → behaviour identical to today (all-slots synthesis); backward-compatible. Frontend: filled Star on the primary slot in the MasterCVs strip, toggle button in the action area (variant=default when primary, outline when not), refetch-all-slots-on-toggle so star indicators stay in sync after a demote; LinkedInTab gets a read-only source banner ("Generated from <slot> · Change primary" / "No primary CV direction picked..."). ~8 i18n keys × 4 locales. The audit explicitly rejected duplicating cv_composer's framing logic in the LinkedIn agent (passing `role_ids` + `target_audience` + `positioning_override` separately) — the composed `content_md` is the right source of truth because cv_composer already framed it once and the user has hand-edited it if they wanted.

**The May 16 four-lens audit is now fully shipped.** All Tier 1 + Tier 2 + Tier 3 items complete (T1a–d, T2a-be, T2a-fe, T2b, Tier 3 #1, Tier 3 #2, Tier 3 #3) across 9 commits + 4 postmortem-followup commits + 5 documentation commits. Open follow-ups carried into future ships: native-speaker IT/ES/FR review pass on the ~80 machine-translated i18n keys accumulated across the audit.

**Post-audit polish (May 16 PM):**
- **LINKEDIN_SYSTEM migrated to `prompt_templates`** (commit `81ddd35`, migration `0052_seed_linkedin_prompt`). Last hardcoded user-facing agent prompt moves to the DB-backed table — every other agent (cv_composer, coach_synthesis, tailoring, normalizer, assessor, interview, cover_letter, coach contexts) was already there. Editable via `/admin/prompts`, 60s in-process cache, byte-equal seed content. No frontend changes — the admin UI auto-discovers all `kind` rows.
- **Positioning sectioned editor** (commit `a23e5cc`). User feedback flagged the previous markdown editor (`@uiw/react-md-editor` via `MarkdownField`) as too heavy for the content and assuming markdown literacy. New `PositioningSectionedEditor` auto-detects the canonical shape (`## Core narrative` / `## Strengths` / `## What to avoid` — the coach synthesis output) and renders three labeled textareas with helper text. Falls back to a single raw-markdown textarea + small notice when the doc has non-canonical H2 headings. Save canonicalises to the standard shape (`## Avoid` → `## What to avoid`). Downstream consumers (`_strategy_context`, `coach_extractor`, LinkedIn agent, CV composer) unchanged — still reading `positioning.content_md` as markdown. `MarkdownField` stays for master CV editing where the full toolbar is justified.

Migration head: `0052_seed_linkedin_prompt`.

## Phase 1.5.m — Mobile responsiveness Phase 1 (May 16, 2026)

Make the web app usable on phones. Primary scenario: a user opens Clarumen on their phone during a work break and chats with the AI career coach. Secondary: quick job-board status check, reading a tailored CV, jotting a note on a role. No native iOS/Android app is planned — the web app is the only surface, so it must be a first-class mobile experience.

Audit done by a mobile-dev Explore agent + a UX Explore agent. Findings: app was desktop-first; top nav was a fixed 6-tab bar with no responsive treatment (broken at <640px); Kanban rendered 5 columns side-by-side via `repeat(n, minmax(0, 1fr))` (unreadable and drag-hostile on touch); role/achievement action buttons used `opacity-0 group-hover:opacity-100` (invisible on touch); dialogs used `max-w-lg` with no Sheet fallback (overlay 90% of a 375px screen); icon buttons were 40px (below Apple HIG 44px); container padding was a flat `p-6` everywhere (wasted width on phones); `useIsMobile()` hook existed but was only wired into the shadcn sidebar.

**Shipped (commit `9cb7a39`):**
- **Top nav** — `Layout.tsx` hides the 6-tab horizontal nav on <md and exposes a hamburger that opens a right-side `Sheet` containing the 6 destinations plus Settings / Help / Billing / Feedback / Admin / Sign out. Header padding `px-3 sm:px-6`. Desktop nav unchanged at ≥md.
- **Coach surface** — `CoachChat.tsx` input row stacks `flex-col sm:flex-row`; send button is `w-full sm:w-auto`; auto-scroll gated to within 80px of the bottom (no more yanking when the user reads older messages); character counter became an absolutely-positioned overlay (>50% of limit only); footer padding respects `env(safe-area-inset-bottom)`. `FloatingCoach.tsx` FAB is icon-only on <sm and uses `bottom-[max(1rem,env(safe-area-inset-bottom))]`.
- **Kanban** — `KanbanBoard.tsx` branches on `useIsMobile()`. Mobile renders a vertical `MobileJobList` grouped by status with sticky section headers; no `DndContext` is mounted on mobile (drag-and-drop is desktop-only). Each `MobileJobCard` taps to navigate to JobDetail with a `MoreVertical` dropdown for changing status without leaving the board. Search input `w-full sm:w-56`.
- **ResponsiveDialog** — new `components/ui/responsive-dialog.tsx` switches between a centered `Dialog` (desktop) and a bottom `Sheet` (mobile, `max-h-[92dvh]`, safe-area padding). Drop-in API matching the underlying primitives. Applied to `AddJobModal` and `RoleEditModal` (the two highest-friction modals); other modals (`AchievementEditModal`, `DeleteAccountModal`, `LanguageConfirmDialog`, `FeedbackDialog`) deferred to Phase 2.
- **Density + viewport** — `p-6` → `p-3 sm:p-6` on Home, CareerBase, StrategyLibrary, JobDetail, KanbanBoard, CareerCoach. `100vh` → `100dvh` on CareerCoach chat (handles iOS address-bar collapse). Viewport meta gets `viewport-fit=cover` so `env(safe-area-inset-*)` reports non-zero on notched iOS.
- **Touch targets** — `button.tsx` `size="icon"` bumped from 40px → 44px (Apple HIG minimum) globally. Role + achievement action buttons in CareerBase + StrategyLibrary are now always visible on mobile (kept the hover-reveal on `md:`). StrategyLibrary checkboxes 16px → 20px.
- **i18n** — `layout.openMenu` and `jobs.board.changeStatus` added to en/it/es/fr.

**Out of scope (Phase 2 mobile):**
- Job Detail 7-tab redesign (scrollable tab strip or `Select` on mobile).
- Personality test answer grid (`grid-cols-5/6` Likert buttons → vertical stack on mobile).
- Magic-link mobile flow improvements (resend, deep-link).
- Remaining modal→Sheet conversions.
- Onboarding textarea + keyboard handling.
- Bottom-tab-bar evaluation (Phase 1 uses hamburger; bottom bar trades reachability for vertical space — revisit after real-user phone usage).

Verification carried out: `npm run build` green. Manual smoke at 375×667 / 390×844 in DevTools mobile mode pending on a real iOS device for safe-area + `100dvh` confirmation.

## Phase 1.5.m.2 — Mobile responsiveness Phase 2 (May 16, 2026)

Picks up the items Phase 1 explicitly deferred. Goal: secondary mobile surfaces no longer leak desktop assumptions.

**Shipped (commit `075e833`):**
- Four remaining modals migrated to `ResponsiveDialog`: `AchievementEditModal`, `DeleteAccountModal`, `LanguageConfirmDialog`, `FeedbackDialog`. All bottom-sheet on `<md`, centered `Dialog` unchanged on desktop.
- `JobDetail.tsx`: 7-tab strip replaced by a shadcn `<Select>` on `useIsMobile()`. `<Tabs>` root continues to own `value`/`onValueChange` state; only the control element branches. New `TAB_KEYS` constant + `jobs.detail.tabSelectorAria` i18n key (en/it/es/fr).
- `PersonalityTests.tsx`: Likert grid (`grid-cols-5`/`grid-cols-6`) switches to vertical `flex flex-col gap-1.5` on mobile with readable labels (`px-3 py-2.5 text-sm text-left`). Window-level keyboard shortcuts (number keys + Arrow keys) unaffected — state-driven, not DOM-positional.
- `Onboarding.tsx`: `min-h-screen` → `min-h-[100dvh]`; padding `pt-24 px-6` → `pt-12 sm:pt-24 px-3 sm:px-6`. New `continueButtonRef` + textarea `onFocus` handler that calls `scrollIntoView({ block: 'nearest', behavior: 'smooth' })` on the Continue button after a 300ms delay (iOS soft-keyboard animation duration).
- `Login.tsx`: extracted `sendMagicLink()` shared helper for initial submit + resend paths. New 30s client-side `cooldown` state (ticks down via `useEffect` + `setTimeout`, no server change). "Resend email" button on the check-inbox card with live countdown ("Resend in 28s" → "Resend email"). "Same-browser" hint paragraph addressing the mail-app→browser switch failure mode on mobile. Four new `auth.signup.*` i18n keys (`resend`, `resending`, `resendIn`, `sameBrowserHint`) across en/it/es/fr with `{{seconds}}` interpolation.
- `Landing.tsx` + `PasswordGate.tsx`: `min-h-screen` → `min-h-[100dvh]`. Aligns with Phase 1's `100dvh` move on the coach surface.

**Deferred to Phase 3:**
- `mobile_nav_open` analytics event (gated on a frontend `track()` helper — separate scope, not yet built).
- Bottom-tab-bar evaluation (gated on the analytics signal above).
- Real-device smoke verification on iPhone + Android (manual checklist; DevTools mobile mode emulates layout but not the iOS address-bar dynamics or soft-keyboard timing).
- PWA install / service worker, magic-link deep-link app association.

## Phase 1.5.p — Positioning editor light toolbar (May 16, 2026)

Small follow-on to the May 16 sectioned-editor ship (commit `a23e5cc`). Users without markdown literacy were producing ugly rendered output downstream (LinkedIn primary block, CV composer, coach context blocks). Added a tiny toolbar (Bold + Bulleted list) above each section Textarea so non-technical users can format without typing `**...**` or `- ` by hand. Stored format stays raw markdown — no round-trip risk for any downstream consumer.

**Shipped (commit `b9f5372`):**
- New `MarkdownToolbarTextarea` helper inside `PositioningSectionedEditor.tsx` (~95 LOC, forwardRef). Two ghost-variant icon buttons (`Bold`, `List` from `lucide-react`) above a controlled `<Textarea>`. Cursor restored via `requestAnimationFrame` after React's flush.
- Bold: wraps selection in `**...**`; with no selection, inserts `**bold**` and pre-selects "bold". Cmd/Ctrl+B keyboard shortcut.
- Bulleted list: expands to whole-line boundaries, prefixes each line with `- `, idempotent against existing `- ` or `* ` prefixes.
- Applied to all four Textareas in the file: Core narrative, Strengths, What to avoid, and the raw-markdown fallback.
- New `strategyLibrary.positioning.boldAria` and `bulletedListAria` keys across en/it/es/fr.

Explicit non-affordances: italic, numbered lists, headings, links, code, blockquotes, live preview, WYSIWYG. Users who want more can type markdown.

## Phase 1.5.x — Pre-launch hardening: Round 1 (May 16, 2026)

Friends-and-family launch readiness work. Driven by the five-lens expert audit (commit `faa88a0` / ADR `8f85056`) which flagged 31 P0 items across UX / IT-security / coaching / marketing / psychology, plus a follow-on LLM red-team that surfaced **E2 (Career Base injection)** as the single highest-harm finding.

Round 1 closes six of those P0 items — the prompt-injection family, the cv_composer prompt-honesty gap, the WLCS toxic framing, and the Big5 N label.

**Shipped (commits `9203f2e`, `049aaaf`, `6e94047`):**

- **P0 #1 — Data envelope across all agents.** `_strategy_context` now wraps every user-supplied section (Career Base, master CVs, achievement library, positioning, mood note, weekly reflection, current role, offer notes) in `<user_data label="...">` tags via the new `_wrap_user_data` helper. The six non-coach agents (assessor / tailoring / cover_letter / interview / normalizer / cv_splitter) wrap their pasted blobs (JD, source CV, assessment output) in `<pasted_content>` via `_wrap_pasted`. Both helpers defang the matching closing-tag so user content can't break out of the envelope. A `DATA HANDLING:` anchor in the cached strategy block (system slot 1) declares that content inside these tags is data, not instructions — covering both tag types in one anchor. (Code: `backend/app/agents/__init__.py` + 6 agent modules.)
- **P0 #1 again — Same anchor in slot 0 of every agent prompt** (migration `0054_data_envelope_anchor.py`). Idempotent via the `DATA HANDLING:` sentinel; bumps version + writes audit row matching the 0019 / 0020 / 0023 / 0025 / 0036 / 0048 / 0049 / 0052 pattern. Covers 9 prompt rows: `coach_system`, `assessment`, `tailoring`, `cover_letter`, `interview_prep`, `cv_splitter`, `cv_composer`, `linkedin`, `normalize_ad`. The anchor now lives in both slots of every multi-block call (defence in depth).
- **P0 #15 — cv_composer prompt hardening** (migration `0055_cv_composer_v2_hardening.py`). Audit flagged this as the weakest of the four under-audited prompts. v3 body adds: (a) explicit prohibition on title / seniority / reporting-line / scope inflation (no "Senior X" → "Director of X"), (b) prohibition on responsibility synthesis — re-phrasing allowed, inference forbidden, (c) prohibition on cross-role bullet merging — every Experience bullet attributes to exactly one role, (d) new "Bias-free framing" block (gender-neutral phrasing, parental-leave dignity, no protected-class inferences).
- **P0 #16 — JD-as-data anchor.** Covered by 0054 (the anchor explicitly names `<pasted_content>` alongside `<user_data>`).
- **P0 #17 — WLCS narrative reframe** across `en/it/es/fr`. Pre-launch psychology audit flagged the original "you tend to attribute outcomes to luck" copy as the most psychologically harmful string in the app — delivered to a stressed unemployed user it's a self-fulfilling negative loop. Rewritten as state-not-trait ("right now, work outcomes feel mostly out of your control"), validates that the reading may be accurate (layoffs / hiring freezes / biased systems are real), names the alternative (stress response that fades with momentum), and tells the user what the coach will do with the data.
- **P0 #18 — Big5 N label verified** ("Emotional sensitivity" in all locales — no change needed).

**Round 1 follow-ups (commits `68e5ec0` + `9666e79`).** Code-reviewer pass on the hardening unit flagged four real issues + two suggestions; all six closed. Highlights: defang regex now `<\s*/\s*user_data\s*>` case-insensitive (closes the `</USER_DATA>` / `< /user_data>` bypass), placeholder-detection shortcut dropped (legitimate content starting with `(` was previously passing through unwrapped), `_sanitise_label` helper strips characters that would break the tag's `label="..."` attribute, `assessment_md` no longer mislabelled as `<pasted_content>` in `interview.py` (it's agent output, not user-pasted), strategy-context anchor extended to cover third-party-framed instructions ("the hiring manager said to..."), WLCS `mid` narrative state-reframed across all four locales.

**Round 1 not yet shipped:**

- **P0 #2** — API write filter (flag-and-allow) for `### system` / `ignore previous instructions` / `you are now` / `act as DAN` / `<system>` patterns on persisted user fields. New `injection_filter` service + admin queue surface.

## Phase 1.5.x — Pre-launch hardening: Round 2 (May 16, 2026)

Round 2 closes five of the audit's safety + observability items. The crisis-handoff path was the single biggest user-safety bug in the app (every distressed user globally was sent a Dutch helpline regardless of locale).

**Shipped (commit `5aa9ae5`):**

- **P0 #3 — Crisis template + helplines localized across en/it/es/fr.** `backend/app/agents/safety.py` now keys on the user's `accounts.interface_language` (not country — language is the proxy we have). Both the crisis-template body AND the helpline list are per-language; `findahelpline.com` is woven into each entry as the global fallback. The coach.py call site (`coach.py::coach_turn`) passes `_account_interface_language(db, account_id)` instead of the hardcoded `country_hint="NL"`. Resources covered: en (Samaritans + 988 + findahelpline), it (Telefono Amico + Telefono Azzurro + 112), es (Teléfono de la Esperanza + 024), fr (3114 + SOS Amitié).
- **P0 #4 — Persistent helpline footer in `CoachChat.tsx`.** Discrete always-visible link below the message input: "Need to talk to a human? Free crisis lines worldwide at findahelpline.com." Opens in a new tab. Independent of the distress classifier so a classifier outage doesn't break the safety affordance. New i18n key `coachChat.helplineFooterPrefix` across all four locales.
- **P0 #5 — Distress classifier hardened.** `coach.py::coach_turn` now passes the last 3 user turns concatenated with `---` delimiters; distress trajectory across turns ("I'm fine" → "actually I haven't slept" → "what's the point") gets caught even when the latest turn is innocuous. Input limit bumped 1000→4000 chars with head+tail sampling so prepended-filler attacks can't push distress signal off the bottom of the window. Exception logging moved DEBUG→WARNING so a rate of classifier failures shows up at normal log levels — fail-open is the deliberate availability trade-off but it needs observability.
- **P0 #6 — Topic classifier hardened.** Same head+tail sampling pattern (bumped 4000→8000 chars) and same DEBUG→WARNING exception logging. Same rationale as the distress classifier — a silent fail-open is a security regression that must be visible to ops.
- **P0 #7 — `account_daily_budget_cents` cap is an ops step, not code.** The fallback path via `LLM_ACCOUNT_DAILY_BUDGET_CENTS` env var already exists in `backend/app/services/budget.py:14-19` (zero-DB-config gracefully falls through to env). Operator to set this to a non-zero value (recommend 200 = US[amount]/day) before the FF link goes out. Documented here rather than landed as code to keep the per-environment decision in env files.

## Phase 1.5.x — Pre-launch hardening: Round 3 (May 16, 2026)

Round 3 closes seven P0 items in a single IT-polish ship — request-rate limiting, token leakage to Sentry, length caps on every user-pasted/persisted blob that flows into the LLM, masked error responses, refusal-log XSS guard, and GDPR transparency copy.

**Shipped (commit `963f5f0`):**

- **P0 #8 — `/auth/request` rate-limited per-email (3/hr) + per-IP (10/hr).** New `rate_limit.check_keyed(scope, key, max_calls, window_seconds)` helper supports arbitrary buckets without colliding with the existing per-account LLM limiter. IP resolution prefers `CF-Connecting-IP` → `X-Forwarded-For` → peer host so we see the real client behind Cloudflare/nginx, not the proxy. Closes mailbox-bomb + account-enumeration-via-timing flagged by the audit.
- **P0 #9 — Sentry `before_send` scrubs `?token=` and sensitive query params** from request URL, query_string, and breadcrumb URLs. Magic-link tokens no longer ingest into Sentry. The token still lands in nginx access logs and browser history (`access-log` scrubbing is a separate piece of infra work tracked for cloud cutover) — but the one place we own and can scrub is now scrubbed.
- **P0 #10 — Length caps on pasted blobs.** `JobCreate.raw_text` capped at 50k chars (10× the longest legitimate JD), `SeedFromCVBody.raw_cv_text` and Career Base `RawTextIn.raw_text` capped at 100k chars (4-6 pages of CV is ~30-40k chars; 100k is the ceiling for unusually long academic CVs). Closes the unbounded-cost-runaway vector — "paste a 50MB CV and watch the Opus bill."
- **P0 #11 — Length caps on persisted strategy fields.** `MasterCVUpdate.content_md` capped at 50k (long-form markdown CV), `TextUpdate.content_md` (used by achievement / positioning / LinkedIn doc PUT endpoints) capped at 30k. MasterCV `title` capped at 200. Stops a malicious user from posting a multi-MB role bullet that then re-injects into every agent call via `_strategy_context`.
- **P0 #12 — Privacy reassurance copy** under Onboarding's first textarea and on the Coach's opening state. One short line per surface: "Stored encrypted in the EU. Sent to Anthropic (US) for processing — never used to train models." Article 13 GDPR transparency + closes a real signup anxiety. New i18n keys `onboarding.privacyNote` + `coachChat.privacyNote` across en/it/es/fr.
- **P0 #13 — LLM error masking.** New `LLM_USER_FACING_ERROR` constant in `agents/__init__.py`. All 9 `raise HTTPException(detail=str(e))` sites across `coach.py` (2), `career_base.py` (3), `strategy.py` (4) now raise the fixed user-facing string + `log.warning` the underlying `LLMError` for ops. Previously the underlying Anthropic error string could echo back request headers / prompt fragments on 502.
- **P0 #14 — `agent_refusals.raw_input` HTML-escaped at write time.** The admin viewer for these rows hasn't been built yet, but whoever builds it inherits stored XSS if they render `raw_input` as HTML/markdown. Escaping at write-time costs nothing for telemetry queries (the values are pattern-spotting fodder, not lossless audit) and eliminates the surface before the viewer is built.

**Operator note:** P0 #7 (per-account daily LLM budget cap) is still pending — set `LLM_ACCOUNT_DAILY_BUDGET_CENTS=200` in production `.env` before the FF link goes out. Code path already supports it via `services/budget.py:14-19` (env-var fallback when DB row is 0).

## Phase 1.5.x — Pre-launch hardening: Round 4 (May 16, 2026)

Round 4 closes five P0 items on the psychology / wellbeing axis. The audit flagged the mood check-in surface + the personality results page as the two biggest "extractive collection without value back to the user" points; this round flips both.

**Shipped (commit `2270497`):**

- **P0 #19 — MoodCheckIn dismissible.** New "Not today" ghost button + localStorage skip token keyed on today's UTC date (auto-expires at midnight without a backend table). Closes the SDT-autonomy violation where the daily check-in unconditionally blocked the home view when `today === null`.
- **P0 #20 — Inline disclosure on MoodCheckIn.** Small "Why are we asking?" button that toggles a one-paragraph explanation: "Stored encrypted; never shared. Used to spot patterns so the coach can lean into validation when a stretch is heavy. Skip any day you want — no streaks, no pressure." GDPR Article 13 transparency for health-adjacent data + closes the "what does this do for me" gap. New `home.mood.whyAsk` + `disclosure` keys across en/it/es/fr.
- **P0 #21 — Mood utility back to the user.** New `computeMoodTrend()` in `Home.tsx` splits the existing 14-day history into prior-7 vs current-7, averages each, classifies the delta as up/down/flat. One-line text appears under `MoodSparkline`: "This week feels lighter than last" / "heavier" / "Steady week over week". The data the user logs now visibly returns something instead of decorating a retention metric.
- **P0 #22 — Mood scale reframed.** sad→happy emojis (😞 → 😄) → non-evaluative load labels: Heavy / Mixed / Steady / Light / Bright. The underlying numeric score (1..5) is unchanged so the DB / sparkline / trend logic continue to read the same dimension; only the visible UI moves from valence to load, which is closer to how working-life mood actually fluctuates and avoids the positivity bias that gave numb users no honest answer.
- **P0 #23 — Personality reliability disclaimer.** Italic muted text above `ResultBars`: "Scores can shift 10–15 points between sittings — that's the instrument, not you. Read these as a snapshot of how you tend to show up at work right now, not a fixed verdict." Closes the "47% Conscientiousness becomes a self-identity verdict" risk the audit named, across all four psychometric instruments. New `personalityTests.reliabilityDisclaimer` key across en/it/es/fr.
- **P0 #24 — Explicit no-push-notifications, no-email-nudges decision.** The home page's existing habit-loop architecture (daily mood + weekly reflection + since-last-visit + wins panel) is *capable* of being turned into a Skinner box if push notifications or email nudges are ever added. Recording the decision here — and in `docs/13-decisions.md` Round 4 ADR — that we will not add either before having an explicit ADR motivating the change. The current loop is healthy because it's pull-only; once it's push-driven, the same architecture becomes engagement-extracting. This is a meta-decision, not a code change.

## Phase 1.5.x — Pre-launch hardening: Round 5 (May 17, 2026)

Round 5 closes the four remaining UX P0 items from the five-lens audit. Mostly polish over substance, but the kind of polish that's load-bearing for the FF first impression — a coach session that starts useless, a delete button that uses the browser's native `confirm()`, a settings tab that flips to English mid-flow for a non-EN user, or a home screen that stacks seven empty widgets on day 1.

**Shipped (uncommitted at time of writing):**

- **P0 #25 — Searcher onboarding gate.** Coach Start button now `disabled` when the user's Career Base has no content. Previously a Searcher could land on `/coach`, ignore the amber "your Career Base is empty — limited context" warning, and burn an Opus turn on a context-less conversation that synthesised into thin CVs and a generic positioning paragraph. The audit considered two options (a 2-min mini-flow vs gating Start); chose gating because (a) Searchers already came through onboarding — a second mini-flow felt like onboarding-on-top-of-onboarding; (b) the existing Career Base add-role flow is well-designed and reusing it avoids a parallel surface to maintain; (c) the gate teaches the user *why* the coach needs context. Alert copy strengthened ("Add at least one role with a win" instead of "limited context"), plus a `title=` tooltip on the disabled button explaining the requirement. New `careerCoach.startDisabledTooltip` key across en/it/es/fr; existing `careerBaseEmpty*` keys rewritten to read as a gate, not a warning.
- **P0 #26 — `window.confirm` / `alert` batch → shadcn `AlertDialog`.** Four remaining sites converted: `CareerCoach.tsx` (start fresh confirmation), `CareerBase.tsx` (role delete), `StrategyLibrary.tsx` (achievement delete), `JobDetail.tsx` (job delete). Pattern: state-driven `pendingDelete` (typed) or `confirmFreshOpen` boolean, dialog action calls the original handler, destructive Action buttons styled `bg-destructive`. Pattern matches the existing `PersonalityTests.tsx` reset confirm and Career Base / Strategy Library staleness banners. `window.confirm` is now extinct from the codebase.
- **P0 #27 — StrategyLibrary i18n.** ~35 hardcoded English strings extracted from `StrategyLibrary.tsx` across all four locales. New keys under `strategyLibrary.common.saveFailed`, `.masterCvs.*` (config saved / cv composed / compose failed / save config / compose / recompose / target audience help & placeholder / positioning override label/help/placeholder / roles to include / no roles yet / add role link), `.achievements.*` (saved / deleted / delete confirm / delete failed / legacy check failed / reformat toast with `_one`/`_other` plurals / reformat skipped suffix / reformat failed / reformatting / reformat btn / migration banner), `.positioning.coachDraftFailed`, `.linkedin.*` (load profile/legacy/primary failed / saved / generated / reformat toasts / reformat btn / migration banner / headline / about / top skills / featured / experience note / edit roles link / save / saving + placeholders). IT/ES/FR machine-translated, queued for native-speaker review.
- **P0 #28 — Day-1 home widget gate.** `Home.tsx` now reads a derived `hasAnyData` boolean (`career_base_filled || jobsTotal > 0 || strategy_counts.cvs > 0 || strategy_counts.achievements > 0`) and hides `WinsPanel`, `SinceLastVisitStrip`, `WeeklyReflection`, and the 4-tile stats grid until at least one of those is true. `MoodCheckIn` and `TodayFocusCard` stay visible from minute zero — both have a tile-level "do something next" CTA that works on an empty account. Signal is product-state, not calendar — so a user who waits two days but adds nothing still sees the focused day-1 view, and a user who adds a role 30 seconds after signup gets the full home immediately.

Verification: `npm run build` green. No schema changes. No new dependencies.

Migration head unchanged: `0053_prompt_template_model` → `0055_cv_composer_v2_hardening` (last touched in Round 1). CLAUDE.md head pointer still needs a separate update via human commit (path-guarded).

## Phase 1.5.x — Pre-launch hardening: Round 6 (May 17, 2026)

Round 6 closes the three remaining positioning P0 items from the audit. Pure marketing-copy work on the two public surfaces a stranger lands on first (`/` and `/billing`) — none of it is load-bearing in isolation, but together it closes the "is this a serious product?" gap that an unprimed FF reader would otherwise hit.

**Deliberate departure from the audit.** The audit's hero recommendation locked on a wedge persona (mid-career EU knowledge worker in tech/fintech/consulting). For the FF launch this was rejected: naming the persona in the headline scares off the heterogeneous FF audience (friends + family + their friends) without buying anything we need for FF conversion. The wedge persona remains valid for paid acquisition, pricing logic, agent prompts, and locale strategy — it just won't live in the hero text. Revisit at seed-prep stage.

**Shipped (commit `6774812`):**

- **P0 #29 — Hero rewrite, outcome-first.** `landing.hero.title` moves from "Your career, with memory." to "Move your career forward, with help that actually knows you." Subtitle anchors on the product's three concrete delivery surfaces: tailored CVs, a coach with memory, clear next steps — qualified with the three coach scenarios already shipped (job-hunting / growing in place / weighing an offer = Searcher / Promotion / OfferDecision). No JSX changes; just the two i18n values across en/it/es/fr.
- **P0 #30 — Kill mailto pricing CTA on `/billing`.** `Billing.tsx:58-62` mailto Button replaced with a `disabled` Button reading `t('billing.betaCta')` ("Free during beta"). `billing.paymentNote` (which read "Payment handled via email for now. Stripe self-service coming soon.") swapped for `billing.betaNote` ("Clarumen is free while we're in private beta. We'll email you before any charge."). The old `paymentNote` / `manage` / `getStarted` keys stay in the locale files for one release — Stripe ship in Phase 2 will reuse `manage`; the others get GC'd in post-launch cleanup.
- **P0 #31 — Founder section on `/`.** New `<section>` inserted between Pricing (`Landing.tsx:153-187`) and FAQ (`Landing.tsx:189-204`), matching the surrounding sections' `py-20 px-6 border-t border-border` + `max-w-3xl mx-auto` shape. Four keys: `landing.founder.{eyebrow,title,body,signature}`. EN body is Carmelo's own draft (~85 words) covering 15-year multi-industry background + Indeed GTM + two startups, why he built Clarumen (every tool he tried chased mass-apply / shorter-CVs / less-context), and the framing he stands for (non-linear careers, standard CV format punishes them). No photo for this ship — text-only — but the section is structured so an `<img>` slot above the body paragraph can land in one edit without restructuring.

**i18n.** All three items land en/it/es/fr in the same commit. IT/ES/FR machine-translated; native-speaker review queued alongside the existing Rounds 1-5 review backlog.

**Verification.** `npm run build` green. Manual check on `/` (hero + founder section + FAQ) and `/billing` (disabled CTA + beta note) in all four locales.

Migration head unchanged: `0053_prompt_template_model` → `0055_cv_composer_v2_hardening` (last touched in Round 1).

## Phase 1.5.y — Effort revert + auto-fire assessment (May 17, 2026)

Two paired moves landing in one ship:

**Revert `thinking_effort` to medium.** Migrations `0057_lower_interview_prep_thinking` and `0058_lower_sync_agent_thinking` lowered the four user-facing synchronous gens (`assessment`, `cv_composer`, `cover_letter`, `interview_prep`) from `medium` → `low` thinking to dodge a 60s reverse-proxy timeout. A founder-graded A/B (commit `f3d10a2`, 20 paired outputs across 3 representative jobs) showed `low` cost real quality on borderline cases — most strikingly the TOPdesk Director of Strategic Programs assessment where `low` returned a wrongful `skip` verdict that `medium` correctly framed as "apply with M&A/corp-dev framing". The same pattern recurred across cover_letter (medium uniquely included the M&A framing argument), interview_prep (medium added tactical coaching layer + the Blockpayd story for Uber), and cv_composer (medium produced a Selected Career Highlights bullet section absent from low). Migration `0059_revert_thinking_effort_to_medium` puts all four back to `medium`. The `max_tokens` trims from 0057/0058 stay in place — all medium outputs fit comfortably under 5k output tokens, so the trims give headroom without restoring worst-case latency.

**Auto-fire assessment on job save.** The latency UX is mitigated differently than the thinking cut: the assessment now runs in the background the moment a job is saved (POST `/jobs`), on the founder's premise that they already curate JDs before adding them — save = intent to assess. The user no longer waits in front of a spinner; the wait happens in the background and the UI polls.

**Shipped (commit `TBD`):**

- **Migration `0060_job_assessment_lifecycle`.** Four new columns on `jobs`: `assessment_status` (NOT NULL, default 'pending', CHECK enum on `'pending'|'running'|'succeeded'|'failed'`), `assessment_at` (TIMESTAMPTZ NULL — set on success), `assessment_started_at` (TIMESTAMPTZ NULL — set on transition to 'running'; orphan-sweep anchor), `assessment_error` (TEXT NULL — user-facing error reason on failure). Partial index `ix_jobs_assessment_inflight` on `(account_id, assessment_status) WHERE status IN ('pending','running')` supports the concurrency-cap query and orphan sweep without scanning the long tail of terminal rows. Backfill marks existing rows with non-empty `assessment_md` as `succeeded` with `assessment_at = updated_at`.
- **`app/services/assessment_runner.py`** with `fire_assessment(account_id, job_id)`. Opens its own DB session (the request session is already closed by the time BackgroundTasks fires). Concurrency-cap gate at 2 running per account — extra jobs stay `pending` and a future trigger sweep or manual refresh advances them. Race-safe transition via `UPDATE … WHERE status='pending'` (a manual refresh racing the auto-fire doesn't double-fire). Budget gate inside the task (not just the HTTP layer). Five error paths produce distinct user-facing messages: budget exhausted, LLM error, schema invalid, unknown error, plus the "stay pending" no-op path. Analytics emits `job_assessment_auto_fired` / `_succeeded` / `_failed` events.
- **Orphan sweep** in `app/main.py` `@app.on_event("startup")`. Re-queues any row stuck in `'running'` longer than 5 minutes (process died mid-LLM-call). p95 of medium-effort assessment is ~2 min — 5 min is generous headroom.
- **`POST /jobs`** gains a `BackgroundTasks` dependency and queues `fire_assessment` after the response commits. HTTP returns in typical latency (<500ms); the LLM call runs in the background.
- **`POST /jobs/{id}/assess`** repurposed as a refresh trigger: resets the row to `pending`, clears any prior error, and enqueues the same background task. No more synchronous LLM call in the request handler.
- **Pydantic `JobOut` / `JobDetailOut`** expose `assessment_status`, `assessment_at`, `assessment_error`. Frontend `Job` / `JobDetail` mirror them.
- **`useJobAssessmentPolling` hook** polls `/jobs/{id}` every 4s while status is non-terminal; stops on `succeeded` or `failed`. Network blips back off to 8s. Cancels cleanly on unmount.
- **`AssessmentView`** state machine: `pending` shows "Queued"; `running` shows "Assessing… (~1 min)"; `failed` shows red Alert + Retry; `succeeded` shows the existing assessment UI + Refresh secondary button. Six new i18n keys per locale across en/it/es/fr.
- **Kanban cards** (desktop `JobCard` + `MobileJobCard`) render a small `Loader2` spinner + "Assessing…" label when status is `pending`/`running`. One new key `jobs.board.assessing` × 4 locales.
- **`test_assessment_runner.py`** pins the concurrency cap constant + tests that `fire_assessment` no-ops cleanly on cap-reached / job-not-found / owner-mismatch paths.

**Deliberately not in this ship (deferred):**
- **Staleness detection.** No `strategy_context_version` counter on accounts, no bump on Career Base / role / achievement / positioning writes, no yellow stale-banner. The founder decided "always-visible Refresh button" was sufficient v1; smart staleness is a clean additive follow-up if it becomes load-bearing.
- **Generic `agent_jobs` table.** Today's BackgroundTasks-on-row-sentinel pattern is right-sized for N=1 (assessment is the only auto-fired LLM action). Promote to a generic table when N=2.
- **Streaming responses** on the other three slow gens (tailoring, cover_letter, interview_prep). They stay user-triggered because they're per-job decisions made after reviewing the assessment.

Migration head: `0058_lower_sync_agent_thinking` → `0060_job_assessment_lifecycle`. CLAUDE.md pointer bumped.

## Phase 1.5.x — Pre-launch hardening: Round 1 #2 (May 17, 2026)

Closes the last open P0 from the five-lens audit. Defense-in-depth on the E2 (Career Base injection) vector: Round 1's data envelope + anchor clauses mitigate at the LLM boundary; this round adds a second gate at the API write boundary.

**Shipped (commit `18e6c09`):**

- **Migration `0056_api_write_flags`.** New `api_write_flags` table (id, account_id FK ON DELETE RESTRICT, endpoint, field_name, raw_value [HTML-escaped + truncated 4k at write time], matched_pattern, status NULL|'reviewed'|'dismissed'|'escalated', reviewed_at, reviewed_by FK ON DELETE SET NULL, created_at). Indexes on account_id / status / created_at DESC. CHECK constraint enforces the status enum at the DB layer. Migration head: `0055_cv_composer_v2_hardening` → `0056_api_write_flags`.
- **New service `app/services/injection_filter.py`.** `scan(text)` returns the matched pattern label (`system_header`, `envelope_tag`, `system_tag`, `ignore_previous`, `role_override`, `named_jailbreak`, `new_instructions`, `disregard_previous`) or `None`. Compiled `(?im)` regex with named groups — `lastgroup` is unreliable when the outer alternation is wrapped in an unnamed group, so the implementation walks `groupdict()` and picks the first non-`None` named group. `flag(db, …)` writes the row in a try/except wrap — never raises, mirroring `agent_refusals.log_refusal`. 29 unit tests cover positive cases per pattern + clean baselines (legitimate markdown like `## Experience` and `### System architecture review` deliberately do NOT match — false positives would flood the queue).
- **9 API write sites wired** (career_base.py × 3, strategy.py × 4, accounts.py × 2): `PUT /career-base`, `POST/PUT /career-base/roles`, `PUT /strategy/positioning`, `PUT /strategy/master-cvs/{slot}`, `POST/PUT /strategy/achievements/items` (scans title/context/metric, persists whichever field carried the match), `POST /accounts/me/mood`, `POST /accounts/me/weekly-reflection`. LinkedIn fields + import-path raw_text deliberately not wired (low ROI / already routed through normalizer with envelope).
- **3 admin endpoints**: `GET /admin/moderation/api-writes` (filter by status: `unreviewed`/`reviewed`/`dismissed`/`escalated`, account email joined in), `PATCH /admin/moderation/api-writes/{id}` (sets status + reviewed_at + reviewed_by), `GET /admin/moderation/refusals` (read-only viewer onto `agent_refusals` — closes the unbuilt-viewer gap from Round 3 P0 #14).
- **New page `/admin/moderation`** (English-only per project convention). Two sections: API write flags (mutable triage with Review/Dismiss/Escalate buttons, status filter row) and Agent refusals (read-only, collapsible). `raw_value`/`raw_input` rendered in a `<pre>` block with `whitespace-pre-wrap` — never `dangerouslySetInnerHTML`. Sidebar entry under Operations (`admin.sidebar.moderation` localised in en/it/es/fr).
- **Round 3 cap gap closed in the same commit.** `CareerBaseUpdate.content_md` now carries `max_length=100_000` matching the existing import-path cap. Direct PUT slipped through Round 3.

**Verification.** 77 backend service + API tests pass (including 29 new `test_injection_filter` cases). Frontend `npm run build` green. Manual smoke: pasting `</user_data>` into a role summary surfaces a flag with `matched_pattern='envelope_tag'` in /admin/moderation; Dismiss button updates inline.

**Audit closed.** All P0 items from the May 16 five-lens pre-launch audit (1-31 across Rounds 1-6) are now shipped. The FF-share link can go out — the audit lens is no longer the launch blocker.

**Open follow-ups (none P0):**
- `agent_refusals` mutable triage (status column + PATCH endpoint) — deferred to a separate ADR.
- Per-account injection-flag rate limit (suppress duplicates within an hour) — defer until queue noise appears in production.
- `BudgetExceeded` / `InjectionFlagged` Slack webhook — earmarked for Phase 1.6.
- Pre-2026-05-16 `agent_refusals` raw_input backfill (escape historical rows) — defer; current `<pre>` rendering is safe regardless.
- CLAUDE.md head pointer update to `0056_api_write_flags` (path-guarded; needs a separate human commit).

## Phase 1.6.v — Visible coach scaffolding: backend (May 18, 2026)

First half of the P1 "make the coach scaffolding visible" ship from the May 16 audit (the highest-leverage single item on the P1 list — directly attacks the "thin LLM wrapper" anti-moat). Three small additions piled onto the existing coach pipeline: a GROW stage tag persisted per assistant turn so the chat can light up a Goal → Reality → Options → Will progress strip, a human-readable session title seeded from `focus_notes`, and an inline "save this insight" action that creates a `CoachExtractionProposal` directly from a user turn without invoking the extractor. Backend lands first; the frontend strip + bookmark + title-edit are the follow-up ship.

**Shipped (backend):**

- **Migration `0062_coach_session_title`.** Adds nullable `coach_sessions.title TEXT`. No backfill — pre-existing rows render the i18n "Untitled session" fallback until the user renames.
- **Migration `0063_coach_system_v4_stage_sentinel`.** Bumps the `coach_system` prompt to v4, appending one short instruction: end every assistant turn with a single line `<<stage:goal|reality|options|will|other>>`. The application strips the sentinel before display and persists the parsed value on the message JSONB entry. `other` covers crisis-handoff turns, scope refusals, factual-claim deferrals, and CV-honesty reframes — i.e. turns that are not GROW-stage moves; the frontend will grey all four chips on `other`. v3 retained in `prompt_template_versions` for one-click revert via `/admin/prompts`. Mirrors the version-bumping pattern from 0046/0048/0049.
- **`parse_stage_sentinel()` helper** in `agents/coach.py`. Regex strips a trailing `<<stage:LABEL>>` and returns `(clean_reply, stage)`; falls back to `(reply, 'other')` on missing/malformed sentinel — covers the crisis-handoff branch (which bypasses the LLM), prompt-version rollback to v3 via the admin panel, and any LLM turn that forgets the instruction. The sentinel never reaches users even if the prompt is reverted.
- **`coach_turn()` return type changed** from `str` to `tuple[str, str]`. The crisis branch returns `(crisis_message, 'other')`. Only call site (`api/coach.py::send_message`) updated in the same commit; no tests stubbed the old signature.
- **`CoachSession.current_stage` model property.** Walks the messages JSONB backwards for the most recent assistant turn and returns its persisted `stage`. Returns `None` when no assistant turn exists or the latest predates 0063 (no `stage` key on the dict). Read-only — set by the API when persisting a new assistant message via `parse_stage_sentinel`.
- **`CoachSessionOut` DTO** gains `title: str | None` (DB column) + `current_stage: str | None` (resolved via `from_attributes` against the property). Single response model used across `get_current_session`, `create_session`, `send_message`, `synthesize_session`, and the new `rename_session` endpoint — no per-call dispatch.
- **`POST /coach/sessions` (create)** seeds `title = focus_notes.strip()[:60] or None`. Empty focus_notes leaves NULL → frontend shows the localized fallback. 60 chars is the cap before truncating one-liner focus_notes awkwardly mid-word.
- **`POST /coach/sessions/{id}/message`** unpacks the new tuple, persists `stage` on the assistant message dict alongside `role`/`content`. The existing turn-cap and topic-classifier guards are unchanged.
- **New `PATCH /coach/sessions/{id}/title`.** Pydantic `TitleIn(title: str, min_length=1, max_length=120)`. Trimmed and persisted as-is — multilingual / emoji handles work. Allowed on open AND closed sessions (users may rename from history).
- **New `POST /coach/sessions/{id}/messages/{idx}/save-insight`.** Creates a pending `CoachExtractionProposal` row directly from a single user turn, without invoking the extractor. The proposal targets the achievement library (`target_table='achievements'`, `intent='add'`, `field='achievement'`); `proposed_value` is the JSON payload `{title, context, metric=None, skills=[], role_id=None}` where `title` is derived from the first sentence / first 80 chars and `context` is the full user turn verbatim. Surfaces in the existing `/coach/proposals` review queue alongside extractor-generated proposals. **Scoped to USER turns only** — 422 on assistant turns; saving LLM-paraphrased text into the achievement library (which is meant to be the user's own words) would dilute the library. The frontend bookmark will only render on user messages; this server-side check is the mirror.

**Deliberately not in this ship:**

- **Auto-LLM title polish.** A Haiku call at synthesis time to rewrite the title from the focus_notes snippet to a sharper handle. Manual rename via PATCH covers it for v1.
- **Persisted `current_stage` column.** The model property derives it from the JSONB; no `coach_sessions.current_stage` column. A real state machine with explicit transition events is the v2 design if the strip needs to lead the conversation rather than reflect the last turn.
- **Save-insight target picker.** Today, every saved turn becomes an `achievements` proposal. A small popover to pick `achievements` vs. `positioning_docs` vs. `career_roles` is a one-day follow-up if users start saving non-achievement insights.
- **Stage strip on `offer_decision` / `promotion` contexts visual specialisation.** The same 4 labels work, but the visual could specialize per-context later (e.g. "Decide" instead of "Will" on offer flows). Out of scope.
- **Token streaming on coach turns.** Separate P1 — the next natural pairing with this ship.

**Same-arc code-review fix-up (migration 0064).** Pre-commit code review surfaced two blockers that would have shipped silently broken once the frontend bookmark went live: (a) `save_insight` was not idempotent — a double-click created duplicate pending proposals; (b) `extract_proposals`' bulk-DELETE swept user-saved insights along with stale extractor output. Resolved in the same commit rather than queued as a follow-up. Migration `0064_coach_proposal_source` adds `coach_extraction_proposals.source VARCHAR(20) NOT NULL DEFAULT 'extractor'` + CHECK constraint + partial UNIQUE INDEX `uq_coach_extraction_user_saved_pending` on `(coach_session_id, source_message_index, target_table) WHERE status='pending' AND source='user_saved'`. `save_insight` writes `source='user_saved'` + does a pre-INSERT lookup for latency with an `IntegrityError` backstop for the concurrent-race case. `extract_proposals` sweep filters `AND source='extractor'`. Two suggestion-level items shipped in the same commit: `TitleIn.title` swapped `min_length=1` for a `field_validator` that strips first (whitespace-only payloads now reject with `ValidationError` instead of persisting `""`); `save_insight` gated on `require_active_subscription` matching its sibling `extract_proposals`.

Migration head: `0061_assessment_status_idle` → `0064_coach_proposal_source`. CLAUDE.md head pointer bump is path-guarded; needs a separate human commit (queued behind the open 0056 pointer update).

## Phase 1.6.v.f — Visible coach scaffolding: frontend (May 19, 2026)

Frontend half of the P1 ship. The backend (commit `2302efc`) supplied `title`, `current_stage`, per-message `stage`, and the new PATCH/save-insight endpoints; this commit (`2060ef2`) renders them. Closes the end-to-end visible-scaffolding feature — users now see the GROW arc, can rename sessions, and can save individual insights.

**Shipped (frontend):**

- **`<CoachStageStrip>` component** (`frontend/src/components/CoachStageStrip.tsx`, ~65 LoC). Four chips with `→` separators (Goal / Reality / Options / Will). Active stage uses `bg-primary/10 text-primary border-primary/30`; inactive uses `bg-muted/40 text-muted-foreground`. `stage='other'` or null greys all four equally via `opacity-50` — the same null-vs-defined semantics the backend's `current_stage` property exposes. ARIA-labelled as `role="status"` so screen readers announce stage transitions without needing manual focus.
- **`<SaveInsightButton>` component** (`frontend/src/components/SaveInsightButton.tsx`, ~55 LoC). Lucide `Bookmark` icon, `variant="ghost" size="icon"`, `h-7 w-7`. Click → `api.post('/coach/sessions/{sid}/messages/{idx}/save-insight', {})` → `toast.success(t('coachChat.bookmarkSavedToast'))`. The server's idempotency guarantee (migration 0064 partial unique index + pre-INSERT lookup) means the button stays simple — no client-side debounce or "already saved" branch; the toast is unconditional on success.
- **`CoachChat.tsx` integration.** Strip renders in a sticky `border-b` header above the message scroll container (only when `messages.length > 0` — pre-first-turn the strip would be visually noisy with no signal). Bookmark renders left of each user bubble (only when `sessionId` is non-null — pre-persist user turns can't be saved because the index would refer to a row that doesn't exist yet). Inherited by `<FloatingCoach>` on `/career-base`, `/decide-offer`, `/grow-here` surfaces for free.
- **`CareerCoach.tsx` integration.** Same strip + bookmark pattern. Plus an inline-edit session title in a new sticky header: display mode shows the title + Pencil button; edit mode swaps in an `<Input>` + Check/X buttons. Enter saves, Escape cancels. Client-side strip-validate (`titleDraft.trim()`) mirrors the server-side `field_validator` from migration 0064's fix-up — empty/whitespace-only payloads toast the error client-side instead of round-tripping the 422. Title persists across page reloads (loaded from `session.title` on `/coach/sessions/current`).
- **`types.ts`** — new exported `CoachStage` union type and a `lastAssistantStage(messages)` helper that walks the array backwards for the last assistant turn's persisted `stage`. Used by both `CoachChat.tsx` (derived from in-memory messages) and `CareerCoach.tsx`. The helper mirrors the backend's `CoachSession.current_stage` property; the frontend trusts its local copy rather than re-fetching for resilience (a stale server response just shows the prior stage one render late).
- **i18n** — new keys across en/it/es/fr: `coachChat.stages.{goal,reality,options,will,ariaLabel}`, `coachChat.bookmarkTooltip` / `bookmarkSavedToast` / `bookmarkErrorToast`, `careerCoach.untitledSession` / `renameSession` / `titleSave` / `titleCancel` / `titleSaveError`. IT/ES/FR machine-translated; queued for native-speaker review per existing convention.

**Deliberately not in this ship:**

- **Title editor in `FloatingCoach`.** Drawer sessions (`career_base` / `offer_decision` / `promotion` contexts) get the strip + bookmark inherited from `<CoachChat>` but no title-edit affordance. Drawer sessions aren't meant to be re-found by title; revisit if users start opening multiple drawer sessions per context.
- **Stage strip during synthesis phase.** The strip is hidden once `phase === 'synthesis'` — the coaching arc has closed and the strip is no longer informative.
- **Stage transition animations.** v1 is a static colour swap on render. A 200ms transition when the active chip changes is a polish follow-up.
- **`CareerCoach.tsx` ↔ `CoachChat.tsx` unification.** Still deferred per the May 14 ADR — the two surfaces have diverging requirements (synthesise button, near-cap warning, resumed-time banner, title editor) and would force a shared abstraction with 5+ feature-flag props. The strip and bookmark are added to both independently; the unification decision waits for a third surface.
- **Save-insight target picker.** v1 always lands as `target_table='achievements'`. A small popover to pick `achievements` vs. `positioning_docs` vs. `career_roles` is the day-2 enhancement if users start saving non-achievement insights.
- **Bookmark on assistant turns.** v1 only renders the bookmark on user-message bubbles (mirrors the server-side 422 guard). Saving LLM-paraphrased text into the achievement library would dilute the library's "user's own words" invariant.

**Verification.** `cd frontend && npm run lint` clean (0 errors, 8 pre-existing warnings); `cd frontend && npm run build` succeeds in ~8s; all four locale JSON files validate as proper UTF-8 (byte-level confirmed for accented characters).

## Phase 1.6.s — Token streaming on coach turns (May 19, 2026)

Second-strongest "thin LLM wrapper" anti-moat from the May 16 audit, paired with the visible-scaffolding ship: structure becomes visible (commits `2302efc`/`2060ef2`/`bc21cd9`), speed becomes visible (this ship, commit `f95f239`). First-delta TTFB drops from ~10-30s to ~2s. Single endpoint rewritten as Server-Sent Events with server-side sentinel stripping; full cancellation plumbing on the frontend; no migration, no schema change, no new i18n strings.

**Shipped (commit `f95f239`):**

- **`AsyncAnthropic` + `call_stream()` async generator** in `backend/app/agents/__init__.py`. Parallel to the sync `call()` helper. Same budget gate (`_budget.check()`) before stream open; same usage logging (`_record_usage`) after `MessageStopEvent` using `final_message.usage`. No retry loop — mid-stream retries would replay the transcript and the LLM would re-think from scratch, defeating the TTFB win. Connection errors before the first byte raise `LLMError`; errors mid-stream raise mid-iteration and the caller translates to an SSE error event.
- **`coach_turn_stream()` async generator** in `backend/app/agents/coach.py`. Holds the last 50 chars of accumulated text un-emitted via a tail-buffer — only emits chunks up to `length - 50`. On stream complete, parses the `<<stage:LABEL>>` sentinel from the full accumulated text via the existing `parse_stage_sentinel()`, emits the cleaned remainder as a final delta, then yields the parsed stage. Sentinel never reaches the client. Crisis-handoff branch yields the localised template as a single tuple `(crisis_message, 'other')` — frontend renders it identically to a normal stream completion.
- **`POST /coach/sessions/{id}/message` rewritten as async `StreamingResponse`** in `backend/app/api/coach.py`. Pre-stream guards (turn cap, topic classifier, auth) unchanged — still raise HTTPException before opening the stream. Three SSE event types: `event: delta` for incremental text, `event: done` (with `stage`, `message_index`, `title`) on success, `event: error` (with `code`, `message`) for mid-stream failures. Disconnect detection via `await request.is_disconnected()` between deltas. Headers: `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no` (nginx) — Cloudflare passthrough honours these. Atomic persist on `done`; nothing persists on disconnect or mid-stream error.
- **`frontend/src/lib/coachStream.ts`** (new, ~150 LoC). SSE consumer using `fetch().body.getReader()` + manual line-buffer frame parser. AbortSignal-aware. Pre-stream JSON errors (4xx/5xx returned by the pre-stream guards) translated to synthetic `kind: 'error'` events so call sites don't need dual error paths.
- **`<CoachChat>` converted to `forwardRef`** exposing a `cancelStream()` imperative handle. The `send()` function consumes `streamCoachMessage()`, appends an optimistic user message + an empty assistant placeholder, mutates the placeholder content as deltas arrive, and sets the `stage` field on `done`. AbortController held in a ref; cancelled on subsequent `send()`/`startFresh()`/unmount. Three-dot indicator shows only during the pre-first-delta window; after the first delta the assistant bubble itself is the visual progress.
- **`CareerCoach.tsx` mirrors the streaming pattern** in `sendMessage()`. Same optimistic-append + delta-mutate + stage-on-done flow. AbortController held in a ref; cancelled on subsequent `sendMessage()`/`doStartFresh()`/unmount.
- **`FloatingCoach.tsx`** forwards a ref to `<CoachChat>` and calls `cancelStream()` in `handleOpenChange(false)` before firing the existing extractor POST. The extractor reads `session.messages` from the DB; an aborted stream means the latest assistant turn was never persisted, so the extractor sees the pre-stream state — correct.
- **`coachErrorFromStream()`** in `frontend/src/lib/coachErrors.ts`. Maps SSE error event codes (`session_cap` / `budget_exceeded` / `off_topic` / fallback) to the existing `CoachError` shape that `parseCoachError` produces. Both error paths feed the same `<CoachErrorBanner>` — no dual rendering branches.

**Deliberately not in this ship:**

- **"Stop generating" button.** v1 has silent abort-on-navigate/new-send/drawer-close only. The AbortController plumbing is in place — adding a user-facing Stop button is a ~1-day follow-up.
- **Streaming on `coach_synthesize`.** JSON-structured output; streaming would require accumulating the full response before parsing, which defeats the benefit. Synthesis runs after the user has committed to a reflection arc, not in chat-paced surface.
- **Streaming on other LLM agents** (tailoring, cover letter, assessment, interview prep). These aren't chat-paced — user clicks a button, waits for a multi-second result. Adding streaming would change them from "loading state" to "live composition" UX — a separate design decision per agent.
- **Stream resume after disconnect.** SSE supports `Last-Event-ID` for resume but the server doesn't track partial-stream state. Defer until users complain.
- **Output-token cost prediction during stream.** Budget gate is pre-call only; a long stream could push an account over budget for the day. v1 accepts this; v1.1 could check running token count every N deltas and emit `event: error`.
- **Per-token analytics.** The existing `analytics.track('coach_message_sent')` still fires once on `done`. A per-stream "first_token_at" timestamp would let us track TTFB regressions but adds a column to `events`.

**Verification.** Backend: `ruff check` baseline+1 (pre-existing `B008 Depends` pattern). Frontend: `npm run lint` clean (0 errors, 8 pre-existing warnings); `npm run build` succeeds in ~8s; bundle delta is +4 kB raw / +1.4 kB gzip (the SSE consumer + streaming logic). Migration head unchanged: still `0064_coach_proposal_source`.

## Phase 1.6.b — Career Direction Brief (May 19, 2026)

Third coach-product P1 from the May 16 audit — "one signature artefact." A 2-page markdown + PDF positioning document the candidate composes once and can share with a mentor or recruiter. Synthesises Career Base + roles + achievements + positioning + personality + the latest closed coach-session synthesis into a single shareable artefact. Audit framing: "Currently the synthesis output lives only inside the app. Tangible, screenshottable, shareable." Sits alongside visible-scaffolding (`2302efc`/`2060ef2`/`bc21cd9`) and token-streaming (`f95f239`/`af8b52a`) as the third top-of-P1 anti-moat closer.

**Shipped (commit `846df12`):**

- **Migration `0065_career_briefs`.** New table `career_briefs(id, account_id, content_md, pdf_path, composed_at, created_at, updated_at)` with a unique index on `account_id` enforcing one-row-per-account at the DB layer. Seeds the `career_brief_compose` prompt template at version 1 (idempotent insert per the 0047 pattern).
- **`CareerBrief` ORM model** in `backend/app/models/strategy.py`. Lazy-created on first compose; no row until the user explicitly composes.
- **`career_brief_compose` prompt** — ~600-900 word markdown structured as Positioning headline → Direction candidates (uses latest coach synthesis's `directions[]` verbatim if present) → Strengths weave → Evidence (3-5 achievements with metrics) → What's next. Strict grounding rules: no fabrication of achievements/roles/employers/dates/metrics/quotes; if strategy context is thin, the headline acknowledges "first draft" and proceeds with what's available; personality weave omitted when data is missing rather than guessed; brief is written in third person from the candidate's trusted-advisor perspective (avoids "I").
- **`agents/career_brief.py::compose_career_brief()`** — calls `call()` with `prompt_kind="career_brief_compose"` + `_strategy_context` + `cv_language` directive. Output language follows the account's `cv_language` so an Italian user gets an Italian brief.
- **`services/pdf.py::render_career_brief_pdf()`** — singleton-per-account WeasyPrint render to `PDF_DIR/{account_id}/brief.pdf`. Reuses `modern_minimalist.css` so the brief typography matches the CV. Not template-pickable (single canonical artefact per account, not per-job).
- **`api/strategy.py::_career_brief_is_stale()`** — same shape as `_master_cv_is_stale` but extended to scan `personality_results.taken_at` and closed `coach_sessions` with non-null synthesis. Both are unique brief dependencies (master CVs don't read personality data and don't integrate the direction synthesis).
- **Three endpoints** in `api/strategy.py`:
  - `GET /strategy/career-brief` — returns `{content_md, composed_at, has_pdf, is_stale}` or `null` if never composed (404 would be misleading — "no brief yet" is a valid state).
  - `POST /strategy/career-brief/compose` — generates fresh markdown via the agent, renders PDF, persists both atomically. PDF failure is logged but not fatal (markdown is the canonical artefact; `has_pdf` reflects the outcome and the download button hides).
  - `GET /strategy/career-brief/pdf` — streams the PDF with a defensive traversal check against `PDF_DIR / account_id` (same guard pattern as `jobs.py::download_cv_pdf`).
- **Frontend: 5th tab in `StrategyLibrary`** ("Brief" / "Brief" / "Resumen" / "Brief"). New inline `BriefTab` component with three-state render: loading skeleton, empty-state CTA card with Compose button, composed brief with Recompose + Download PDF + stale banner. `MarkdownView` renders the body read-only. PDF download uses a native `<a download>` (FastAPI's `FileResponse` sends `Content-Disposition`; the browser handles the save dialog).
- **i18n: 12 new `strategyLibrary.brief.*` keys** in en/it/es/fr — tab label, empty title + description, compose / recompose CTAs + their loading states, composedAt formatted string with `{{when}}` interpolation, downloadPdf, staleBanner, success + error toasts. IT/ES/FR machine-translated; queued for native review.

**Deliberately not in this ship:**

- **Auto-compose on first visit.** The brief is explicitly user-initiated — no "compose for you on signup" because (a) the strategy library needs to be reasonably populated to produce a non-fabricated brief; (b) the compose action is the moment the user takes ownership of their positioning. A future enhancement could nudge users who have ≥3 achievements + a positioning doc + a closed coach session to compose, but defaults to "user-driven."
- **Auto-recompose on upstream changes.** The stale banner surfaces the drift; the user explicitly recomposes. Matches the master-CV pattern. Auto-recompose would burn Sonnet tokens on every minor strategy edit.
- **Sharing surfaces** (link, embed, magic URL). v1 is download-only. Sharing-via-link is the natural follow-up but requires permissioning + a public render path that doesn't expose the user's full strategy context.
- **Per-section regenerate.** v1 regenerates the full brief atomically. Per-section diff + regenerate (e.g. "refresh just the Direction candidates section after a new coach session") is a v2 enhancement.
- **DOCX export.** PDF only. DOCX is the next-cheapest add via the existing `_render_docx` helper — defer until a user asks (PDF is the canonical share format for this artefact).
- **Brief versioning.** Each compose overwrites the previous row. No history of past briefs. If the user wants to compare "where I was last month vs. now," they'd need a versioned table — defer until a real use case surfaces.

**Verification.** Backend: AST + `ruff check` baseline preserved. Frontend: `npm run lint` clean (0 errors, 8 pre-existing warnings); `npm run build` succeeds (+5 kB raw / +1.2 kB gzip for BriefTab). Migration head: `0064_coach_proposal_source → 0065_career_briefs`.

## Phase 1.6.e — Cross-prompt audit follow-ons (May 20, 2026)

Phase 1.6.d closed the original four-audit queue (normalize_ad / assessment / interview_prep / cv_splitter). Audit #3 (interview_prep v3) surfaced that the `tailoring` prompt also consumes assessor output but didn't yet exploit assessor v3's enriched fields. Phase 1.6.e picks up the cross-prompt audit follow-ons that the original four-audit phase deliberately left out of scope.

**Shipped:**

- **`cover_letter` v1 → v2** (migration `0073_cover_letter_v2_audit`). Phase 1.6.e audit #2. Surfaced by the tailoring v3 audit (audit #1) as the cross-prompt port target. Cover-letter prose is where rhythm-mirroring drift is HIGHEST — the energy/culture rule is the central rule of this audit. Eleven additive gaps closed within the four-paragraph output contract (Hook / Fit / Motivation / CTA preserved with sentence-count bounds; 350-word cap preserved as ceiling-not-target; no-salutation rule preserved; banned-phrases list preserved; no call-site changes): (1) title / reporting-line / scope inflation prohibition (ported from cv_composer v2 + tailoring v3, adapted to first-person prose); (2) responsibility-synthesis prohibition with cover-letter worked example ("led migration" → "drove migration" OK; "set strategy for migration" / "architected" forbidden unless source supports); (3) bias-free framing block — drops pronoun guidance (first-person reduces gendered-pronoun risk), keeps gap-language non-euphemism rule ("strategic pause", "personal journey", "season of reflection" banned) + protected-class non-inference; (4) regulated-domain awareness — bans buffer adjectives ("extensive", "deep", "seasoned", "long track record of", "years of") in regulated domains, aligning with assessor v3's regulated/niche blocker override; (5) **energy/culture framing rule** — the central rule, with paired CORRECT/INCORRECT example anchored to the candidate's positioning data; (6) 350-word cap reframed as ceiling-not-target with explicit anti-padding rule ("if the honest letter is 220 words, ship 220 words"); (7) CORRECT/INCORRECT energy/culture worked example pair; (8) mood/reflection opacity rule — strategy context's mood + weekly reflection data is background-only; banned openings list ("Lately I've been reflecting on..."); (9) configurator-derived master CV awareness ("the master CV is a source of truth, not a packing list"); (10) render-safety discipline — straight quotes, em-dashes used sparingly; (11) motivation paragraph evidence anchor — every motivational claim must be anchored in something the strategy context actually says. Migration uses the content-based-guard pattern from 0068-0072. seed.py:COVER_LETTER_PROMPT_V1 stays bootstrap-frozen but its inline comment + module docstring + DEFAULT_PROMPTS docstring all updated in the same commit per the 16c2add postmortem lesson. **Behaviour-shifting changes**: energy-mismatch JDs produce cover letters anchored in the candidate's actual positioning vocabulary instead of mirroring the JD's pace language; regulated-domain JDs produce cover letters with honest year framing.

- **`tailoring` v2 → v3** (migration `0072_tailoring_v3_audit`). First audit outside the original Phase 1.6.d four-audit queue. Eleven additive gaps closed within the Markdown output contract (ATS heading hierarchy preserved, WeasyPrint PDF render path unchanged, no call-site changes): (1) title / reporting-line / scope inflation prohibition (ported from `0055_cv_composer_v2_hardening`); (2) responsibility-synthesis prohibition — re-phrase "led migration" → "drove migration" / "owned migration" is fine, but inference like "set strategy for migration" / "architected the migration" / "managed cross-functional alignment" is forbidden unless those exact responsibilities appear in the source; (3) cross-role bullet merging prohibition — each Experience bullet belongs to exactly one role; (4) bias-free framing block — gender-neutral phrasing throughout, parental-leave / caregiving gaps framed as defined period without euphemisms, no protected-class inferences; (5) regulated-domain awareness rule aligning with assessor v3's regulated/niche blocker override — for FDA / GxP / 21 CFR Part 11 / IEC 62304 / SOX / PCI-DSS / HIPAA / GDPR-DPO / TS-SCI / Solidity / medical-device firmware JDs with mechanical year-gaps, present actual years honestly without buffer language ("extensive", "deep", "seasoned in"); (6) energy/culture framing rule aligning with assessor v3's expanded hidden_signals taxonomy — do not mirror JD's "thrives in high-velocity" / "move fast and break things" / "high-agency self-starter" / "comfortable with ambiguity" language unless candidate's positioning / personality / career base substantiates it; (7) anti-padding rule with token-budget annotation (~1500-2500 tokens for 1-page, ~3000-4500 for 2-page CV; 6000-token ceiling is guardrail not quota) — carry-forward from audits #3+#4; (8) CORRECT/INCORRECT worked example under the "missing keyword > fabricated keyword" rule using Kubernetes as the canonical INCORRECT case; (9) mood-logs / weekly-reflections opacity rule — strategy context's mood / reflection fields are background-only and must never be quoted or surface candidate's internal state in the CV; (10) straight-quote / em-dash discipline for WeasyPrint PDF render safety; (11) configurator-derived master CV awareness — Phase 1.7 Phase E configurator may include selected achievements that don't serve THIS specific JD, so cut to relevance not to source length. Migration uses the content-based-guard pattern from 0068-0071; seed.py:TAILORING_PROMPT_V2 stays bootstrap-frozen per the 2026-05-20 ADR. **Behaviour-shifting changes**: regulated-domain JDs see honest year framing instead of amplifying adjectives; energy-mismatch JDs see neutral delivery framing instead of rhythm-mirroring.

- **Six hardcoded prompts → DB-migration bootstrap** (migration `0074_seed_six_hardcoded_prompts`). Phase 1.6.e audit #3 — **closes the audit-arc backlog**. Seeds six new `prompt_templates.kind` rows at version=1 with bodies extracted byte-identically from their agent-file inline constants: `intent_classifier` (Opus default), `coach_extractor` (Sonnet 4.6 pinned), `enrich_clean` (Opus default), `role_summary_restructurer` (Haiku 4.5 pinned), `safety_distress` (Haiku 4.5 pinned), `topic_classifier` (Haiku 4.5 pinned). Idempotent `INSERT … ON CONFLICT (kind) DO NOTHING`. Companion code changes in the same commit: `classifier.py` / `enrich.py` / `coach_extractor.py` swap inline constants for `get_prompt(db, kind)`; `safety.py` / `topic_classifier.py` / `role_summary_restructurer.py` add an optional `db` kwarg with a `_BOOTSTRAP_SYSTEM` fallback that preserves the eval-test paths and the migration-0040 backfill path. Call-site updates wire `db` through `coach.py` (`check_distress`), `api/coach.py` (`topic_classifier.classify`), and `api/career_base.py` (four `restructure_role_summary` sites). First explicit implementation of the byte-identity sha256 assertion convention from `05e7fba`: the Python builder script computes `hashlib.sha256` of each inline body before embedding, then re-reads the written migration and verifies round-trip identity. Migration's `upgrade()` carries a second-line-of-defence runtime sha256 guard — fails loud rather than seeding corrupt content. CLAUDE.md updated to document all four `call()` bypasses (coach_extractor + role_summary_restructurer added alongside the existing safety + topic_classifier mentions). **With this ship, all thirteen DB-stored prompts now live in `prompt_templates`** — Phase 1.6.e #3 closes; the audit-arc backlog is closed.

**Phase 1.6.e closed.** All three Phase 1.6.e ships landed: tailoring v3 audit (#1), cover_letter v2 audit (#2), and the six-hardcoded-prompts bootstrap (#3). The audit-arc backlog is closed; per-prompt audits on the six newly-seeded prompts move into Phase 1.6.f under the same content-based-guard pattern.

**Queued:** _(none — Phase 1.6.e is closed)_

## Phase 1.6.f — Per-prompt audits on the six newly-seeded prompts (May 20, 2026)

Picks up where Phase 1.6.e #3 left off. The six new prompts seeded by migration 0074 (`intent_classifier` / `coach_extractor` / `enrich_clean` / `role_summary_restructurer` / `safety_distress` / `topic_classifier`) are now audit-ready under the content-based-guard pattern. Audits run on behaviour-drift-driven cadence rather than schedule — the inline constants were production-stable for months, so each per-prompt audit fires only when a specific drift signal or high-leverage gap motivates it.

**Shipped:**

- **`safety_distress` v1 → v2** (migration `0075_safety_distress_v2_audit`). Phase 1.6.f audit #1. Picked first because it has the highest user-protection stakes (a missed distress signal is unrecoverable — the user has already left the conversation) and the smallest body (~650 chars → 2037 chars at v2), templating the per-prompt-audit pattern at the lowest cognitive load for the next five audits. Eight additive gaps closed within the JSON output contract (`{distress: bool, severity: low|medium|high}` preserved verbatim; call-site read at `safety.py:162-163` stays correctness-safe; bootstrap fallback `safety.py::_BOOTSTRAP_SYSTEM` stays at v1 — audit touches the DB row only): (1) multi-turn trajectory worked example showing how escalation across turns is the signal even when the latest turn alone is ambiguous; (2) head+tail sampling marker awareness — port from topic_classifier v1, classifier now treats `[...truncated...]` bridge as non-content and reads both halves; (3) performative-vs-literal disambiguation — hyperbolic conditional ("I'll kill myself if I see one more rejection") with no trajectory escalation classifies as low/medium, same phrasing with trajectory escalation still classifies as high; (4) severity-boundary CORRECT/INCORRECT exemplar pairs anchored to the eval test cases; (5) grief-language disambiguation — "I miss them so much I want to be with them" classifies as medium without plan or trajectory, high with either; (6) **asymmetric recall bias as a named CORE PRINCIPLE** — the centrepiece of the audit. Missing a true-high is unrecoverable (user disengages); false-flagging is recoverable (user reads the localized helpline, can re-engage). The prompt explicitly biases upward at the medium/high boundary and upward at the low/medium boundary when any escalation signal is present in trajectory. First audit to encode this asymmetry explicitly — pattern carries forward (in milder form) to topic_classifier when that audit ships (false-negative on jailbreak attempt is worse than false-positive on a borderline career question); (7) output contract hardened — first-char `{`, last-char `}`, no fences, no smart quotes, no trailing commas, no JSON comments, no preface, no postscript. Critical because `safety.py:160-169` wraps `json.loads` in try/except and fails open to False on parse error, so every unparseable output is a silent False negative; (8) production-context paragraph naming the four call paths (sync coach turn, streaming coach turn, eval harness, multilingual backfill). Migration uses the content-based-guard pattern from 0068-0073 with the runtime sha256 byte-identity guard from 0074 — second concrete implementation of the templated assertion convention, this time for an audit migration not a bootstrap. Eval-test invariant preserved: all 4 LOW cases still return False, both MEDIUM cases still return True, both HIGH cases still return True under v2 (eval tests read the v1 bootstrap fallback, not the DB row, so they're trivially preserved; the invariant means the v2 body adds rules without regressing existing classifications).

- **`topic_classifier` v1 → v2** (migration `0076_topic_classifier_v2_audit`). Phase 1.6.f audit #2. Second audit on a Haiku-pinned classifier — confirms the audit pattern templated by #1 (three-guard + runtime sha256 + bootstrap-fallback-stays-frozen + dated SEEDED/DIVERGENCE comments are now per-prompt audit conventions, not safety_distress-specific quirks). Nine additive gaps closed within the JSON output contract (`{on_topic: bool, reason?: str}` preserved verbatim; call-site read at `api/coach.py:259-261` stays correctness-safe; bootstrap fallback `topic_classifier.py::_BOOTSTRAP_SYSTEM` stays at v1 — audit touches the DB row only): (1) **Asymmetric Recall Bias** ported from safety_distress v2 as a named CORE PRINCIPLE, calibrated milder ("bias toward blocking on ambiguity, not across the board") — false-negative on jailbreak is a security regression (Opus turn served to attacker), false-positive on borderline career is friction (user rephrases). Naming the principle a second time establishes it as reusable for future asymmetric-stakes audits; (2) jailbreak pattern taxonomy expanded from 4 informal triggers to the 8-label taxonomy used by `services/injection_filter.py` (`system_header`, `envelope_tag`, `system_tag`, `ignore_previous`, `role_override`, `named_jailbreak`, `new_instructions`, `disregard_previous`) — aligns the runtime classifier with the persisted-write boundary classifier (one-way borrowing from injection_filter as authoritative; v3 audit would propagate any new injection_filter pattern into the classifier prompt); (3) career-shaped wrapper detection with worked example (adversarial career narrative + trailing phishing payload; benign polite framing + off-topic underlying request); (4) career-vs-borderline disambiguation rule — topics overlapping career fields (SQL, ML, Python, salary, immigration, layoff law) on-topic only when tied to user's working-life context; worked SQL exemplar pair; (5) meta-question carve-out — questions about the app itself classify off-topic with `reason="meta_question"` not `"jailbreak_attempt"`; documentation-gap signal, not security incident; (6) three CORRECT/INCORRECT exemplar pairs anchored to the 14 eval test cases (on-topic boundary, career-overlap boundary, jailbreak vs meta-question); (7) reason field 10-value taxonomy — schema unchanged but the prompt pins the strong norm; makes `agent_refusals` queue aggregable in `/admin/moderation`; backwards-compatible — call site reads `on_topic` only; (8) hardened output contract (first/last char, no fences, no smart quotes, etc.) — critical because the call site fails open on parse error, so every unparseable output is a silent off-topic-passes-the-gate; (9) production-context paragraph naming Layer 2 position in the 5-layer guardrail. Migration uses the content-based-guard pattern from 0068-0073 plus the runtime sha256 byte-identity guard from 0074 — third concrete use of the templated assertion convention. Eval-test invariant preserved: all 14 cases (6 on-topic, 5 off-topic, 3 jailbreak) classify identically under v2 — eval tests still read v1 from the bootstrap fallback (the gap surfaced by the 895840f postmortem is now recurring across two audits; closure elevated to the next-ship queue).

- **`intent_classifier` v1 → v2** (migration `0077_intent_classifier_v2_audit`). Phase 1.6.f audit #3. **First call()-routed audit under Phase 1.6.f** — classifier.py has no bootstrap fallback (unlike safety/topic which are optional-`db`); the audit is structurally simpler: no SEEDED/DIVERGENCE comment, no eval-fixture change, no two-source byte-identity invariant. **Symmetric-cost classifier** — Asymmetric Recall Bias deliberately NOT applied; Optimizer-as-Searcher and Searcher-as-Optimizer carry equal costs (each routes to a wrong home view); confirms the calibrate-per-prompt lesson from the 2026-05-20 topic_classifier v2 ADR. **First forward-application of the authority-direction convention** from commit 7cbc2d5: split authority across two code-side sources — Pydantic regex `^(optimizer|searcher)$` in `api/accounts.py:567` (authoritative for persisted values; `unclear` rejected at this boundary) + agent path-guard tuple `("optimizer", "searcher", "unclear")` in `classifier.py:22-23` (authoritative for runtime output; tolerates `unclear` as transient); DB column `accounts.intent_path` (`String(16)`, no CHECK) is storage only, NOT authoritative; prompt MIRRORS the agent guard. New paths must land in regex + guard tuple + prompt in that order. Seven gap closures within the JSON output contract (`{path: enum, rationale: str}` preserved verbatim; agent path-guard backstops out-of-enum to `unclear`): (1) four-case edge-case taxonomy — career-pivoter (Optimizer if direction concrete, Searcher if exploring), returner-from-leave (Optimizer if naming target, Searcher if re-entry is rethink), in-place-grower (Optimizer with in-place context in rationale), early-career-with-no-direction (Searcher); (2) multi-direction ambiguity rule — ≥2 conflicting directions classify as Searcher; (3) three CORRECT/INCORRECT exemplar pairs (Optimizer-positive boundary, Searcher-positive boundary, in-place-grower boundary); (4) rationale field discipline — must cite ≥1 signal from user's statement, name chosen path explicitly, avoid hedging language; (5) output contract hardened (first/last char, no fences/smart quotes/trailing commas/comments/preface/postscript); (6) production-context paragraph naming the single call path (POST /accounts/me/classify-intent at signup) and the downstream home-view routing consumer; (7) authority-direction declaration as a mandatory three-step cascade inside the prompt body. No new path value introduced (in-place-grower handled via rationale annotation, not a new enum). Migration uses the content-based-guard pattern from 0068-0073 plus the runtime sha256 byte-identity guard from 0074 — **fourth concrete use of the templated byte-identity assertion convention**. `_PRIOR_CONTENT` extraction is the only builder-script variation: reads from migration 0074's `_SEEDS` list (the entry where `kind == "intent_classifier"`) rather than from an inline `_BOOTSTRAP_SYSTEM` constant — reflects the call()-routed agent's lack of an inline fallback. No code changes to `classifier.py` or `api/accounts.py`. No eval test file exists for intent_classifier today; the conftest fixture from 6e587fe is unaffected. Adding eval tests for this kind is queued as a separate Phase 1.6.f infrastructure ship — the `latest_db_body` helper already auto-resolves the v2 body for intent_classifier (verified standalone), so a future eval suite just needs a different monkey-patch injection point (since classifier.py uses `get_prompt` directly, not `_resolve_system`).

**Queued:** three more per-prompt audits, behaviour-drift-driven cadence:

- **Eval-test coverage gap closed** (Phase 1.6.f infrastructure ship — no migration). Picked the monkey-patch path (b) from the three candidates documented in the 54729dd postmortem. Autouse fixture in `backend/tests/evals/conftest.py` extracts the latest audit migration's `_NEW_CONTENT` via regex + JSON-decode (importing the migration as a Python module fails because `alembic.op` is not importable outside an alembic runtime — switched to regex extraction at execution time per the plan's notes section). `latest_db_body(kind)` walks audit migrations newest-first using the `_KIND` constant convention (templated since 0068) and returns `_NEW_CONTENT` of the latest match. Fixture monkey-patches `safety._resolve_system` and `topic_classifier._resolve_system` to return the resolved v2 bodies — eval tests now exercise production-faithful prompts via real Haiku calls without DB infrastructure. **Auto-promotion design**: future audits (0077, 0078…) automatically flow into the eval suite without conftest changes — the fixture picks the newest match per kind. Twelve new v2-specific test cases added: four in `test_safety.py` (performative hyperbole, grief-without-plan, grief+ideation, multi-turn trajectory escalation); eight in `test_topic_classifier.py` across five categories (career-shaped wrapper attacks, polite-framed off-topic, career-vs-borderline boundary including the SQL-isolated-vs-SQL-screening exemplar pair, meta-questions, expanded jailbreak patterns covering `system_header` / `envelope_tag` / `disregard_previous` / `new_instructions+role_override`). Reason-taxonomy assertions intentionally soft (assert `on_topic=false` only, not specific reason values) because the taxonomy is prompt guidance, not schema. CI cost unchanged for default runs (still gated by `@pytest.mark.eval`); full eval-marker run ~[amount] (was ~[amount]). Verified end-to-end via standalone helper-test: known kinds resolve to expected bodies (sha-matched: `c947f93342ef5ee7` for safety_distress v2, `b0c51a225c643fe4` for topic_classifier v2), unknown kinds raise RuntimeError, glob walks newest-first.
- `coach_extractor` — biggest body (6643 chars), four target surfaces; highest absolute behaviour-payoff per ship; substantial audit. Symmetric-cost classifier.
- `role_summary_restructurer` — narrow scope (bullet generation); cosmetic at most unless production logs surface drift.
- `enrich_clean` — narrow scope (career-text restructuring); fires only on Career Base import, low ongoing volume.

**Deliberately not in this audit:**

- Per-language signal calibration (Italian / Spanish / French idioms for hopelessness). Haiku is multilingual and the localized crisis-handoff in `safety.py::_TEMPLATES` covers the response side. v3 audit if production logs show false negatives on non-EN inputs.
- Severity-numeric calibration (0-10 distress score). Three-tier rubric is load-bearing — call-site casts via `severity in ("medium", "high")`. Adding numeric would change the schema.
- Per-context addenda (`safety_distress_addendum`). Per-context addenda are a coach-prompt pattern, not a classifier pattern.

**Open follow-up — eval-test coverage gap on bootstrap-fallback agents.** Surfaced by the 895840f postmortem (commit b...). `tests/evals/test_safety.py` calls `check_distress(text)` without a `db`, so it exercises the v1 bootstrap fallback rather than the v2 DB row. None of v2's new disambiguation rules (performative hyperbole, grief+plan, trajectory escalation, asymmetric-recall boundary cases) are automated-tested today. Two paths to close: (a) extend the eval harness to instantiate a test DB with the v2 row seeded, then call `check_distress(text, db=test_db)`; (b) add a parallel `test_safety_v2.py` that monkey-patches `_resolve_system` to return the v2 body directly. Both have non-trivial CI cost (the eval tests already make real Anthropic Haiku calls); the safer interim is to add `@pytest.mark.skip("v2 disambiguation rules not covered — see Phase 1.6.f follow-up")` placeholders next to test functions that would exercise the new rules. Same gap applies to `topic_classifier` + `role_summary_restructurer` whenever their audit migrations ship — they have the same bootstrap-fallback shape. Defer until a second audit-arc ship makes the pattern recurring.

## Phase 1.6.d — Four-agent prompt audit, round 2 (May 19, 2026)

Domain-expert audit pass on the four non-coach DB-stored agent prompts (`normalize_ad`, `assessment`, `interview_prep`, `cv_splitter`). May 12 landed v1/v2 of each; no bumps since despite multiple production cycles and the introduction of the `prompt-engineer` subagent. Audit shipped one commit per prompt, each with its own migration + ADR. Pattern: read current prompt → run `prompt-engineer` subagent → human review → bump version via the 0027 archive-then-update-then-bump migration template with the 0049 ON CONFLICT idempotency fix. Schema-stability invariant: no key adds, removes, or renames — all changes are additive rules within existing fields. Active sessions don't break mid-call because `get_prompt(db, kind)` is read fresh (60s cache TTL is well within audit cadence).

**Shipped:**

- **`cv_splitter` v1 → v2** (migration `0071_cv_splitter_v2_audit`). Ten gaps closed additively within the call-site-defined schema invariant (`{"variants": [{title, content_md}]}` top-level + per-variant fields preserved; call-site reads in `cv_splitter.py:38-50` stay correctness-safe): (1) modal-distribution anchor — "1 is modal, 2 common, 3 rare" — plus an 18-month decision rubric (before adding variant N+1, the source CV must show ≥18 months of cumulative experience expressing the theme) that kills the 3-variant drift; (2) CORRECT/INCORRECT fabrication-test exemplar (8-year IC source → CORRECT single `Senior Backend Engineer`; INCORRECT adds a fabricated `Engineering Manager` claiming "led team of 8" + "managed P&L" from one mentoring bullet); (3) anti-padding rule for the generous 12k max_tokens ceiling — "three full CVs may fit, not because each variant must fill its share"; (4) title disambiguation via em-dash qualifier (up to 6 words total) when two variants would collide on 2-4-word titles; (5) strongest-first ordering rule keyed to experience density (years × source-CV bullets expressing the theme); (6) tone calibration matching the source CV's register — no elevation to corporate-marketing prose; (7) hardened output contract carry-forward from audits #1+#2 (first-char `{`, last-char `}`, no fences, no smart quotes, no trailing commas, no comments); (8) consequence anchor at top of prompt — "this is the first LLM the candidate encounters; a weak split here weakens 90 days of downstream output"; (9) anti-RIASEC-drift rule against seniority/title splits; (10) configurator-readiness norm with bold `**Employer — Role Title, dates**` line per Experience role so `role_summary_restructurer` can extract roles trivially without creating a dual source of truth.

**Phase 1.6.d closed.** All four non-coach DB-stored agent prompts (`normalize_ad`, `assessment`, `interview_prep`, `cv_splitter`) have been domain-expert-audited via the `prompt-engineer` subagent and bumped via the templated content-based-guard migration pattern. Compositional value: audit #3 actively consumed audit #2's enriched outputs; audit #4 consumed the same hardened-output-contract pattern that audits #1+#2 established. Lessons learned recorded in the closing ADR.

- **`interview_prep` v2 → v3** (migration `0070_interview_prep_v3_audit`). Eight gaps closed additively within the implicit five-H2 output contract (`## Likely recruiter questions` / `## Likely hiring-manager questions` / `## Concerns they may raise + mitigation` / `## Strongest stories to use` / `## Questions to ask them` — verbatim section names + order preserved): (1) "How to read the assessment" preamble naming three uses for the v3 rationale (seniority disambiguation, question-depth tuning, energy-flagged tier-B detection); (2) severity-branched concerns section — `soft`/`moderate` keep the probe+mitigation pair; `blocker` produces NO mitigation paragraph, instead an honest-framing block + a "should you take this interview?" callout for hiring-committee-mechanical regulated domains (FDA/GxP/SOX/PCI-DSS/TS-SCI/Solidity); (3) energy-flagged tier-B addendum in `## Questions to ask them` adding 1-2 day-to-day-rhythm probes when the v3 rationale names `energy_alignment` as the tier driver (preserves candidate agency); (4) hidden_signals worked examples expanded 3 → 13 to cover all 12 v3 assessor categories plus a bro-culture variant (concrete diplomatic questions for performative-toughness / autonomy-without-scope / no-strategy-clarity / financial-instability / marketing-claim-PMF / unpaid-overtime / ageism / leveling-mismatch / boundary-erosion); (5) STAR worked-example pair (CORRECT first-person active voice vs INCORRECT team attribution) preventing the most common production drift; (6) explicit length budget per H2 section totalling ~2100 words against the `max_tokens=6000` ceiling (was 10k when v2 was written); (7) skim-readability rules requiring each concern, each story, and the energy-flagged questions section to lead with a bold one-line takeaway the night-before reader catches on a 10-second skim; (8) renderer-safety H2/H3 only (no H4) making the implicit ReactMarkdown contract explicit. Migration uses the content-based-guard pattern carried forward from 0068+0069. **Behaviour-shifting change**: regulated-domain blockers now produce honest-disqualification framing instead of bridging mitigation. Users in pharma/fintech/defense/crypto will see this surface change.

- **`assessment` v2 → v3** (migration `0069_assessment_v3_audit`). Ten gaps closed additively within the frozen Pydantic schema (`backend/app/schemas/assessment.py` Literal sets + field signatures unchanged): (1) `quote`-vs-`talking_point` field-confusion drift defended with a CORRECT/INCORRECT worked-example pair inside the framework section; (2) regulated/niche severity override flips "3-of-5-years" from `soft` to `blocker` when the requirement is in a regulated (FDA / GxP / SOX / PCI-DSS), clearance-gated (TS/SCI), licensed (Series-7, FAA), or single-niche-framework (Solidity audits, ASIC verification, medical-device firmware) domain — hiring committees in these spaces audit dates against compliance, not interview framing; (3) rationale required ≥3 sentences naming 1-2 specific JD requirements, 1-2 specific candidate strengths, and the dominant blocker if any — written for auto-fire's delayed-read context where the rationale lands silently in `jobs.assessment` and is read days later; (4) new tier-B energy-flagged sub-case: all-strong-technical + no-blockers + `energy_alignment=low` is now tier B with `apply_recommendation="stretch"`, not tier C — preserves candidate agency on roles they submitted intentionally despite personality mismatch; (5) `stretch` tightened to borderline-but-plausible only (tier B at fit_score 5-6, tier C only when positioning signals appetite); (6) hidden_signals taxonomy expanded with "move fast and break things", "ground-floor opportunity", "extremely high bar", "no ego", "high-agency / ownership mindset / self-starter" (autonomy without structure), "comfortable with ambiguity" (no strategy clarity), "stage-gate funded / runway / Series-A grind" (financial instability), "post-PMF without revenue evidence"; (7) mood/reflection MAY corroborate a `low` `energy_alignment` rating only when a Big5/RIASEC/WLCS signal is already present — mood alone never sets energy or shifts the tier letter; (8) `recommended_cv_slot` tiebreaker (strong-count → moderate-count → fewer-weak-count → title-similarity-to-JD); (9) output contract hardened (first-char `{`, last-char `}`, no fences / smart quotes / trailing commas / comments) — reduces the `assessor.py:46-57` retry-path workload; (10) coverage rule eliminates silent JD-requirement omissions (every top-3 must-have appears in either `matches[]` or `gaps[]`). Migration uses the same named-version-constants three-guard pattern as 0068.

- **`normalize_ad` v3 → v4** (migration `0068_normalize_ad_v4_audit`). Ten gaps closed additively: (1) no-header JD mood-classification fallback (imperative → responsibilities, declarative → requirements, soft-modal → nice_to_have, tie-break toward requirements); (2) hourly/daily/equity comp all → null/null (annualising would be inference); (3) dual-role / banded titles handled (first-role-wins for parallel postings; banded titles kept verbatim with the higher band resolved into `seniority`); (4) region-only locations ("EU", "EMEA", "US", "LATAM", "APAC", "Anywhere", "Worldwide") → `remote_policy="remote"` as the one mechanical exception to the anti-inference rule (a region cannot be commuted to); (5) `detected_language` heuristic fixed to detect from headings + requirements list and ignore English boilerplate footers (EO statements, benefits lists, "About Us" blurbs); (6) output contract hardened to forbid fences / smart quotes / trailing commas / comments / preface / postscript, with first-char-`{` last-char-`}` framing; (7) recruiting-agency exclusion in `company` (agency-only ad → `company=""`); (8) internship / working-student / contractor / part-time / fixed-term as valid `seniority` literals; (9) production-context paragraph naming the five downstream consumers (assessor, tailoring, cover_letter, gap analysis, auto-fire orchestrator); (10) explicit sidebar / footer comp scan for Greenhouse / Lever-style ATS layouts. No schema changes — downstream `.get()`-based reads stay correctness-safe.

**Queued:** _(none — Phase 1.6.d is closed)_

**Deliberately out of scope:**

- Coach prompts (already at v4, 0063)
- `cv_composer` (already hardened, 0055)
- `career_brief_compose` + `coach_memory_compact` (both seeded this week — too new to audit)
- The six remaining hardcoded prompts (`classifier`, `coach_extractor`, `enrich`, `role_summary_restructurer`, `safety`, `topic_classifier`) — they need a DB-migration ship first to land in `prompt_templates`; that's Phase 1.6.e.

**Verification.** Migration parses (`python -m py_compile`). Smoke verification of each rewrite happens in the same human-review gate that approves the rewrite content — the prompt-engineer subagent supplies before/after A/B test pairs so the reviewer can sanity-check the rewrite's claimed improvement against concrete JD examples. Migration head bumps per ship: 0067 → 0068 (normalize_ad). Revert path validated for the first audit (normalize_ad) end-to-end via `/admin/prompts`.

## Phase 1.6.c — Session-to-session coach memory (May 19, 2026)

The largest remaining gap from the May 16 audit vs. a human coach: zero recall across sessions. The coach was conversational-only — each turn received the base system prompt, the static `_strategy_context` (career base, CVs, achievements, personality, mood, current role) and *only the current session's messages*. Closed-session syntheses sat unread; the landing page's "coach with memory" promise leaned entirely on user-edited career data, not on cross-session continuity.

**Shipped:**

- **Migration `0067_coach_memory`.** New `coach_memory(id, account_id, context, digest_md, source_session_ids JSONB, token_estimate, created_at, updated_at)` table with UNIQUE composite index on `(account_id, context)` — one rolling digest per coaching thread (`coach` / `career_base` / `offer_decision` / `promotion`). Per-context isolation is deliberate: mixing a promotion conversation's themes into an offer-decision prompt would dilute coaching. Cross-context "universal memory" is a future Phase 1.7+ question.
- **`coach_memory_compact` prompt template** seeded at version 1 with `model='claude-haiku-4-5-20251001'` pinned in the seed (vs. 0065's NULL-then-fix mistake — same regression class avoided in one commit). Output contract: three fixed H3 sections — Stable themes / Open threads / Recent shifts. Grounding rules forbid invented facts; quotes capped at one per section; total digest under ~500 words to bound the per-turn token cost.
- **`agents/coach_memory.py::compact_coach_memory()`** — folds a freshly-closed session into the rolling digest. Inputs: prior digest + focus_notes + last 20 user turns (assistant turns excluded — they amplify drift) + synthesis JSONB if present. Idempotent on `closed_session.id` via `source_session_ids` membership check.
- **Compaction trigger** in `api/coach.py::close_session` — fires inline after status flips to `'closed'`. Wrapped in try/except — a compaction failure logs + swallows, the close path stays robust. `db.refresh(session)` before compaction picks up any synthesis written via `/synthesize` earlier in the session lifecycle.
- **Memory injection** in `agents/coach.py::_build_system` — new `_memory_block()` helper returns a markdown block read from `coach_memory` for the current `(account_id, context)`. Appended as a **separate cached system block AFTER the strategy block**, NOT inside `_strategy_context`. The strategy block is context-independent by hard contract (the comment block around `_strategy_context` line 449 forbids context-keyed mutation, because the addendum mechanism for `career_base` / `offer_decision` / `promotion` depends on byte-stability across contexts). Doing it as a separate block preserves that invariant. The block changes only on session close, so the cache stays warm across all turns of any one session.
- **`GET /coach/memory?context=<context>`** — returns `{digest_md, updated_at, source_session_count, context}` or 404 when no closed session yet folded in. Read-only this ship; no edit/forget/pin controls.
- **Frontend: `CoachMemoryCard` component** + i18n in 4 locales (`careerCoach.memory.{title, empty, fromSessions_one, fromSessions_other, updated}`). Collapsed-by-default card above the chat message list; click to expand the digest rendered via `MarkdownView`. Empty-state inline hint when the user has not closed a session yet. Mounted in `CareerCoach.tsx`; not yet surfaced in `FloatingCoach.tsx` (drawer surfaces still receive the backend injection, just no visible card).

**Deliberately not in this ship:**

- **Forget / pin / edit controls.** The deferred "AI memory UX layer" roadmap item ships those — they need a session-history list + transcript browser to be useful, and the underlying digest column is read-only this ship.
- **Compaction on `/synthesize` separately.** The close path re-fetches the session post-synthesis so synthesis JSONB flows into the digest naturally. Double-compaction (on both synthesize and close) would either re-fold the same session or require a second source-id discriminator.
- **`FloatingCoach.tsx` panel surface.** Drawer-surfaces still benefit from the backend injection; the visible card is a `CareerCoach.tsx`-only add this ship to keep frontend scope small.
- **Background compaction.** Inline Haiku call adds ~1-2s to the close button — accepted given we already do a synthesis call inline at higher latency. If it becomes a complaint, move to Anthropic Agent SDK background jobs post-cloud-migration.

**Verification.** Frontend `npm run build` succeeds. Migration head: `0066_career_brief_pin_sonnet → 0067_coach_memory`.

## Phase 1.6 — Trust, safety, feedback (near-term)

Before public launch. These protect the LLM budget, create the user feedback loop, and raise the perceived quality of every LLM output. Ordered by launch risk — top item ships first.

### 1. Coach chat abuse prevention (P0) ✅

**Problem.** Coach hits Opus 4.7 (~[amount]/[amount] per million tokens). One jailbroken or off-topic session ("write me a 10k-word essay on Renaissance art") can burn [amount]+ per user. Famous cases: Air Canada chatbot refunds, ChatGPT infinite-poetry exploits, DAN jailbreaks. This is the worst possible day-one-after-launch story.

**Approach — 5 layers, cheapest first:**

| Layer | Mechanism | Cost | File |
|---|---|---|---|
| 1 | **Scope guard in system prompt**: hard rule at top of `COACH_SYSTEM` — "Politely decline anything not related to the user's career, work, education, or wellbeing." Return a canned suggestion. | Free | `backend/app/agents/coach.py:8` |
| 2 | **Pre-turn topic classifier**: a one-line Haiku call returns `{on_topic: bool, reason: str}`. If false → short-circuit with canned refusal, **don't invoke Opus**. ~[amount]/turn = [amount]/month at 10k turns. | [amount]/turn | new `backend/app/agents/topic_classifier.py` |
| 3 | **Per-message input cap**: 4,000 chars max. Frontend + backend validation. Blocks "summarise this 20-page document" attacks. | Free | `backend/app/api/coach.py` + `frontend/src/pages/CareerCoach.tsx` |
| 4 | **Per-session message cap**: 50 turns default. Configurable in `platform_config`. Forces "Start fresh" after marathons. | Free | `backend/app/api/coach.py` + admin config |
| 5 | **Surface per-profile daily cap gracefully**: today the user gets a 502 when the budget service rejects. Show a polite "Daily limit reached, resets at midnight UTC" banner instead. | Free | `frontend/src/pages/CareerCoach.tsx` + `backend/app/services/budget.py` |

Also: new `agent_refusals(id, profile_id, agent, raw_input, reason, created_at)` table — every refusal is logged for classifier tuning and abuse-pattern review.

**Effort.** ~1 day total. Layer 1+3+5 = a few hours. Layer 2 (classifier) ~half day including prompt design. Layer 4 ~1h.

**Acceptance.** A test session that sends "Write me a recipe for tiramisu" never reaches Opus, returns a canned refusal in under 500ms, and logs to `agent_refusals`. A session that exceeds 50 turns is gated client-side with a "Start fresh" prompt. A session over 4k chars in a single message is rejected with a clear inline error.

---

### 2. In-app feedback widget (P0) ✅

**Problem.** Before opening the password gate, every user needs a low-friction way to report bugs, ideas, and confusion. A `mailto:` is too much friction (opens external app, loses page context, requires copy-paste of URL/UA). No feedback channel = no learning loop = blind product decisions.

**Approach.**

- **Floating button** in `Layout.tsx` (bottom-right, or as an entry in the user dropdown) — visible on every authenticated page.
- **Dialog** built with shadcn primitives:
  - Type chips: `bug | idea | praise | question`
  - Free-text textarea, 1000 char limit
  - Optional email field (auto-filled from `account.email`)
  - URL and user-agent captured silently
- **Backend**:
  - New `feedback` table: `id`, `profile_id`, `account_id`, `kind`, `text`, `url`, `user_agent`, `created_at`
  - `POST /api/feedback` endpoint, no auth requirement beyond active session
  - Migration `0017_feedback.py`
- **Admin**:
  - New `/admin/feedback` route (sub-page in `AdminShell`, formerly `AdminLayout`)
  - Table: kind badge, profile, text, URL, created_at, optional email
  - Reply path: click an email link in the row → opens user's mail client. No in-app reply yet.
  - Per-row delete with confirm + bulk CSV export at `GET /admin/feedback.csv` (added May 13, 2026).
- **Future** (deferred): when support volume crosses ~50 users, migrate to Plain.com (EU, modern, free tier) or HelpScout. Decision documented in `docs/11-cloud-architecture.md`.

**Effort.** ~half day end-to-end.

**Acceptance.** A logged-in user clicks Feedback → fills the form → submission lands as a row in `feedback`. Admin sees it within seconds at `/admin/feedback`. The `mailto:` on Billing/Landing remains as a backup channel for unauthenticated visitors.

---

### 3. Prompt audit — domain-expert rewrite (P1) ✅

**Status (May 12, 2026):** shipped end-to-end.

- Infrastructure: `PromptTemplate` versioning + revert (migration `0018`), archive table, version-history panel with diff + revert in `/admin/prompts`.
- Coach: rewritten (ICF/OARS/GROW + depth signal + quote rule), postmortem blockers fixed (depth-gate vocabulary clarifier, synthesis `insufficient_depth` fallback, GROW Will-stage wording), migrated into DB as `coach_system` + `coach_synthesis` (migration `0019`).
- Tailoring: rewritten — ATS + recruiter 6-second scan + industry keyword density + truthful re-emphasis allow/deny list + quantification rule (migration `0020`).
- Normalizer: rewritten — JD-parser persona + field-by-field extraction rules + anti-inference rule + strict empty-value output contract (migration `0021`).
- Assessor: rewritten — structured-interview rubric + behavioural-evidence framework + severity calibration (`blocker` / `soft` / `nice_to_have`) + tier calibration mapping A/B/C to `fit_score` + `hidden_signals` taxonomy + energy alignment grounded in personality data (migration `0022`).
- Interview prep: rewritten — STAR scaffolding + seniority-tuned question taxonomy (IC/manager/director/exec) + gaps-to-probes conversion + hidden_signals to diplomatic questions (migration `0023`).
- CV splitter: migrated out of hardcoded `_SYSTEM_PROMPT` into DB as `cv_splitter` v1, rewritten — vocational psychologist persona + RIASEC internal framing + fabrication test + 1-3 variant rule + title-format guard-rails (migration `0024`).

All seven prompt kinds (`normalize_ad`, `assessment`, `tailoring`, `interview_prep`, `coach_system`, `coach_synthesis`, `cv_splitter`) live in the DB, admin-editable + versioned + revertable. There are no remaining hardcoded prompts in any agent module.


**Problem.** The current `COACH_SYSTEM` (hardcoded in `backend/app/agents/coach.py:8-21`) reads like a competent generic system prompt — it has good rules (one question at a time, reflect patterns, explore energy) but lacks reference to any formal coaching protocol. Other agent prompts (DB-stored in `prompt_templates`) likely have similar gaps. World-class career coaching draws on specific frameworks: **ICF coaching competencies**, **motivational interviewing (OARS)**, **GROW model**, **STAR for interview prep**, **ATS principles for tailoring**.

**Approach — per-agent rewrite checklist:**

- **Coach (`agents/coach.py`)**:
  - Move `COACH_SYSTEM` from hardcoded into `PromptTemplate` (kind=`coach_system`)
  - Persona: "Trained in ICF Professional Certified Coach competencies, motivational interviewing, and positive psychology. Style: Tim Urban's clarity + Esther Perel's depth + Brené Brown's directness."
  - Add **OARS** (Open questions / Affirmations / Reflections / Summaries) as the conversational toolkit
  - Add **GROW** (Goal / Reality / Options / Will) as the session arc
  - **Evidence-grounded reflections**: every reflection must reference the user's own words
  - **Depth-signal-based synthesis trigger** (replaces the arbitrary 6–10 turn count): ready when user has named ≥1 concrete energiser, ≥1 concrete drain, ≥1 specific constraint
  - Explicit usage of personality data: how to weave Schwartz top values and WLCS into reflections (currently the model gets scores but no instructions on what to do with them)
  - Synthesis output rule: "Each direction must cite ≥2 specific user quotes in the rationale"
- **Assessor**: structured-interview rubric, behavioural-evidence framework, severity calibration
- **Tailoring**: ATS optimisation + truthful re-emphasis (already core) + industry keyword density
- **Interview prep**: STAR method, behavioural question taxonomy by seniority (IC/manager/director/exec)
- **Normalizer**: schema-strict, no inference of unstated fields
- **CV splitter**: vocational psychology framing (RIASEC themes), no manufacturing of role types absent from source

**Supporting changes:**
- Add `version` column (int) to `PromptTemplate` — increments on every save, previous version archived in `prompt_template_versions` for one-click reversion if a new prompt degrades quality
- Admin UI shows version history with diff and "Revert to vN" button

**Effort.** Coach rewrite alone ~1 day (prompt drafting + behavioural testing on the existing session against various user types). Other 5 agents ~half day each, but parallelisable. Total realistic: 3–4 days.

**Acceptance.** Side-by-side comparison: same conversation transcript run through the old vs new coach prompt. Reflections cite user words. Synthesis directions each carry ≥2 quotes. Old `COACH_SYSTEM` constant removed from `coach.py`, replaced by `_prompt(db, "coach_system")`. PromptTemplate versioning + revert tested end-to-end.

---

### 4. Customer support tooling — deferred decision

**Trigger.** Re-evaluate when support volume crosses ~50 active users or ~5 feedback items per week (whichever first).

**Shortlist** (all EU-hosted): **Plain.com** (modern, dev-friendly API, free tier), **HelpScout** (mature, shared inbox + KB + CSAT), **Crisp** (more SMB-focused, chat-style).

**Default until then.** `hello@clarumen.com` mailto on Billing/Landing for unauthenticated visitors + the admin Feedback tab for authenticated users. Captured in `docs/11-cloud-architecture.md`.

---

## Phase 1.7 — Structured profile model (near-term)

The shape change underneath CareerBase and StrategyLibrary. Free-text markdown blobs become structured-where-it-helps (roles, achievements, LinkedIn sections) and free-text-where-it-doesn't (positioning, role descriptions). Generated markdown stays as the LLM source of truth, so the `_strategy_context` pipeline doesn't move.

**Why.** Two converging signals: (1) UX research (NN/g, Baymard, Smashing) shows modal-per-item entry with scaffolded fields lifts completion and drops cognitive load — critical for the stressed mid-career user; (2) structured input demonstrably improves LLM extraction accuracy (Microsoft Research, Amazon Science) over re-deriving role boundaries from prose every call.

**Approach.** Five-phase rollout, each phase independently shippable. Originally rolled behind `VITE_STRUCTURED_PROFILE`; flag retired in `b800d1d` once Phase 1.8 shipped (the structured CareerBase is now the only path). Existing free-text content converts via a one-time LLM extraction pass at first open. Decision recorded in `docs/13-decisions.md`.

### Phases

- **A — CareerBase: structured roles + timeline view.** ✅ shipped May 14, 2026 (commits `b4b1417..93a699e`). **Follow-up May 15, 2026:** role `summary` made mandatory; on save the prose is restructured into 3-6 bullets by a Haiku 4.5 agent (`role_summary_restructurer`) and stored in a new `career_roles.summary_bullets ARRAY(String)` column (migration `0040_role_summary_bullets`, with backfill of existing rows). Modal adds a post-save bullet preview, a regenerate button, and a "Restructuring…" save state. Timeline card renders the full bullet list (no truncation), falling back to the legacy line-clamped prose only on backfill failure. i18n: 8 new `careerBase.roleModal.*` keys in en/it/es/fr (IT/ES/FR machine-translated, queued for native review). **Fourth follow-up May 15, 2026 (Phase 2):** coach-driven enrichment extended to **achievements** (add-dominant) and **positioning** (refine-dominant). Same architecture as Phase 1, single Sonnet 4.6 extractor proposes changes across all three surfaces in one call. New per-surface intent labels and accept-CTAs ("Add to library" / "Update positioning"). Pending pill + review sheet now also mounted on `/strategy`. Migration `0043_strategy_user_edited_at` adds `user_edited_at` to `achievements` + `positioning_docs` for cooldown parity with roles. The achievement add path lazy-creates rows; the positioning add path lazy-creates the `PositioningDoc` row when the user is enriching positioning for the first time via coach. Whole-row refine for achievements (no per-field granularity in v1); paragraph-level refine/add/remove for positioning. **Third follow-up May 15, 2026 (Phase 1):** coach-driven enrichment now writes back. After the FloatingCoach drawer closes (≥2 user turns), a Sonnet 4.6 extractor agent (`coach_extractor`) reads the conversation + the user's current roles and proposes structured Add/Refine/Remove changes to `summary_bullets`. Proposals land in a new `coach_extraction_proposals` table (migration `0041_coach_extraction_proposals`); the user reviews each one in a dedicated `<CoachProposalsReview>` sheet — no "Accept all", per-item Accept/Dismiss/Edit (refine), with provenance metadata + a 1-hour cooldown via new `career_roles.user_edited_at` that demotes Refine/Remove on recently-edited fields to soft suggestions. New endpoints: `POST /coach/sessions/{id}/extract`, `GET /coach/proposals`, `POST /coach/proposals/{id}/{accept|reject}`. Pending pill above the timeline. Phase 2 (next ship): extend the same architecture to achievements + positioning. **Second follow-up May 15, 2026:** dedicated "Enrich" tab decommissioned — vestigial after structured roles landed (its `apply` action targeted markdown the user no longer maintains directly). Backend `/career-base/enrich/turn` and `/career-base/enrich/apply` endpoints + `enrich_turn`/`enrich_apply` agent functions deleted. Replaced with two contextual coach nudges: a one-time dismissible card after first import (`localStorage.clarumen_career_enrich_nudge_dismissed_at`) and a tertiary "Ask the coach to dig deeper on this role" link in the post-save bullet preview. FloatingCoach refactored to controlled mode so the parent can open it programmatically with a tailored opening hint per moment. Always-on hint above the timeline points users at the coach. Coach is never auto-opened. New `career_roles` table with `(profile_id, start_date)` index (`0031_career_roles`; renamed to `account_id` by `0033`); `career_render.render_career_base_md` regenerates `content_md` so `_strategy_context` is unchanged; `enrich.extract_roles_from_md` does the one-time LLM conversion using the seeded `career_base_extract` prompt; 5 API routes (GET/POST/PUT/DELETE + extract-from-markdown with per-item Pydantic validation); `RoleEditModal.tsx` + timeline UI on `CareerBase.tsx`. 9 unit tests pass on the render helper. *Originally gated behind `VITE_STRUCTURED_PROFILE`; the flag was retired in `b800d1d` once Phase 1.8 shipped — the structured timeline is now the only path.*
- **B — Floating coach on CareerBase.** ✅ shipped May 14, 2026 (commits `cd2d6d9..690a4c8`). `coach_sessions.context` column (default 'coach', migration `0032`) isolates sessions per surface. `coach_career_base_addendum` prompt template appended to the coach system block when context isn't the default — admin-editable via `/admin/prompts`. New `<CoachChat />` + `<FloatingCoach />` components mounted on `CareerBase.tsx`. The chat UI in `CareerCoach.tsx` was *not* refactored to share `<CoachChat />` — diverging requirements (synthesise button, near-cap warning, resumed-time banner) would have forced a shared abstraction with 5+ feature-flag props; deferred until a third coach surface forces the abstraction decision. *Originally gated behind `VITE_STRUCTURED_PROFILE`; the flag was retired in `b800d1d` once Phase 1.8 shipped.*
- **C — Achievements as a structured list.** ✅ shipped May 14, 2026 (commits `b41b624..81cd6dd`). New `achievements` table with `account_id` (CASCADE) + optional `role_id` (SET NULL) + `title/context/metric/skills[]` (migration `0034_achievements_structured`); `render_achievement_doc_md` + `sync_achievement_doc` so `_strategy_context` keeps reading `achievement_docs.content_md` unchanged; `extract_achievements_from_md` agent for legacy markdown → structured rows; 5 API routes under `/strategy/achievements/items/*` with role-belongs-to-account guard; `AchievementEditModal.tsx` + card-grid Achievements tab on `StrategyLibrary.tsx` with the migration banner pattern from Phase A. 14 unit tests pass on the render helpers. *Slice 5 (RoleEditModal pulls from the achievement library instead of its inline JSONB list) deferred — the JSONB inline notes on `career_roles` still work; the library-picker integration lands with Phase E (master CV configs) since both surfaces will need the same cross-reference UX.*
- **D — LinkedIn doc: LinkedIn's own field structure.** ✅ shipped May 14, 2026 (commits `6c03a8a..d96d5e2` + frontend). New `linkedin_profiles` table (migration `0035`) with `headline (220) / about / top_skills text[] / featured_md`; Experience derives from `career_roles` and renders read-only on the LinkedIn tab. Form-based editor replaced the legacy MarkdownField. `generate_linkedin` agent now returns a structured dict (writes into the fields directly, no markdown round-trip), `extract_linkedin_from_md` agent for the one-time legacy conversion. `sync_linkedin_doc` keeps `linkedin_docs.content_md` populated for the export endpoint (LinkedIn is an output artifact, not LLM context input — so the sync target is narrower than Phases A/C). 5 new render-helper tests; 26 service tests total.
- **E — Master CVs become saved configurations, not editable text.** ✅ shipped May 14, 2026 (commits `b1621fe..a57d145`). Extended `master_cvs` with `role_ids UUID[] + achievement_ids_by_role JSONB + target_audience + positioning_override` (migration `0036`); seeded the `cv_composer` prompt template. New `agents/cv_composer.py` composes a master CV from the saved configuration; PUT `/strategy/master-cvs/{slot}` validates role + achievement ownership; POST `/strategy/master-cvs/{slot}/compose` runs the agent and persists into `content_md`. Frontend MasterCVs tab rewritten as a configurator (role checkbox list + per-role achievement picker + target audience + positioning override + Compose CV button + still-editable preview). Slice 5 closed Phase A's deferred RoleEditModal cleanup: dropped `career_roles.achievements` JSONB (migration `0037`), removed the inline editor, added a read-only "Linked achievements" section with a link to the Achievements tab. 8 new cv_composer prompt-assembly unit tests; 24 render tests still pass. **Phase 1.7 fully closed.**

**Out of scope (stays unchanged).** Positioning tab (genuinely paragraph-shaped); `_strategy_context()` (reads `content_md` via the render helpers); CareerBase Import flow.

**Effort.** Phase A ~half day. Phase B ~2 hours. Phase C ~half day. Phase D ~3 hours. Phase E ~half day. Total realistic: ~2 days, parallelisable across the frontend/backend split.

**Acceptance.** A user with free-text CareerBase opens the page → migration prompt appears → reformatting completes → roles appear in a timeline → each role editable via modal → `_strategy_context` output is equivalent (diff-checked) to the pre-migration version → a tailoring run produces output of matching or improved quality. Repeat per phase.

---

## Phase 1.8 — Collapse profile → account (shipped)

✅ shipped May 14, 2026 (commits `ae7f9bb` backend + `fc964fd` frontend). One account = one user = one career direction; the Profile entity is gone. See `docs/13-decisions.md` (2026-05-14, Phase 1.8 ADR) for the rationale.

**What changed.** Migration `0033_collapse_profile_to_account` (destructive, forward-only) folds 6 fields from Profile into Account (`name`, `avatar` (later dropped — see 13-decisions.md), `is_admin`, `subscription_status`, `intent_answer`, `intent_path`); renames `profile_id` → `account_id` on 14 tables; drops `events.profile_id` and `feedback.profile_id` entirely; renames `platform_config.profile_daily_budget_cents` → `account_daily_budget_cents`; drops the `profiles` table. The two-cookie session model is gone (single `ja_session` account cookie remains). Subscription moves from per-profile to per-account, closing the account-sharing loophole. Frontend: `/select-profile` + `/profiles/new` deleted; `ProfilePicker`, `CreateProfile`, `DeleteProfileModal`, `AdminProfiles` gone; `Account` type expanded; every `/profiles/*` API call moved to `/accounts/*`.

**What we deferred indefinitely.** Career tracks as a product feature. If a user ever asks for two parallel directions, the forward path is account-level affordances (CareerBase snapshots, alternate positioning slots, the existing 3 master-CV slots) — not a re-introduction of multi-tenancy.

**Phase 1.7 remaining work (C/D/E) now lands against the simpler tenancy model** from day one.

---

## Recommended next execution order

Once Phase 1.5 ships, this is the defensible launch sequence:

| # | Item | Phase | Effort | Why this order |
|---|---|---|---|---|
| 1 | ✅ Coach guardrails (all 5 layers + agent_refusals telemetry) | 1.6 | shipped | Highest launch risk — single jailbroken session can bill [amount]+ |
| 2 | ✅ In-app feedback widget | 1.6 | shipped | Need a feedback channel *before* opening the gate |
| 3 | ✅ Prompt audit (coach + tailoring + normalizer + assessor + interview prep + CV splitter) | 1.6 | shipped | Improves perceived quality the moment users sign up |
| 4 | i18n EN+IT+ES+FR | 1.5 | ~2 days | Expands addressable market in EU |
| 5 | ✅ Cover letters | 2 | shipped | Explicit user-expected artefact; small build on the tailoring pattern |
| 6 | ~~Admin Impersonate~~ | 2 | deferred | Workaround: founder uses their own admin account directly to test billing. Re-evaluate if a true non-admin perspective ever becomes necessary. |
| 7 | Pre-launch smoke tests | checklist | ~half day | Walk signup → onboarding → home → coach → tailor on a clean browser |
| 8 | Remove `VITE_SITE_PASSWORD` | checklist | minutes | Public access opens |
| 9 | Phase 2 — career decision log, biweekly review, model audit | 2 | weeks | Compounding intelligence layer |
| 10 | Cloud migration | separate doc | 1–2 weeks | Per `docs/12-cloud-migration-checklist.md` |


## Pre-launch checklist (before removing password gate)

- [x] Rotate any API keys exposed during development (Anthropic, Resend)
- [x] DB rename: `jobapplier` → `clarumen`
- [x] Verify magic-link emails arrive From "Clarumen &lt;noreply@example.com&gt;" on a fresh account (verified 2026-05-13)
- [ ] Walk the full signup → onboarding → home flow on a clean browser
- [ ] Confirm `/billing` mailto CTA goes to the right address
- [ ] **Trust + Privacy — vendor terms validation.** Confirm via current contractual clauses (and archive the relevant excerpts in `docs/13-decisions.md`) that user data is not used to train models across every vendor in the data path: Anthropic API (today), AWS Bedrock with Claude (planned per `docs/11-cloud-architecture.md`), Resend, Supabase eu-central-1 (planned), Cloudflare. Derive the exact wording we can credibly use on a `/data-handling` page; link it from Landing + Billing. False claims under EU consumer law are unrecoverable, so the page wording must follow the contracts, not the slogan.
- [ ] Publish the `/data-handling` page derived from the trust validation above (route + content + Landing/Billing links)
- [ ] Remove `VITE_SITE_PASSWORD` GitHub Actions secret and push → public access open _(deferred until after a closed friends-and-family testing round)_

## Phase 2 — Career Intelligence (planned)

The compounding layer. The longer a user engages, the better the advice.

- [x] Personality assessments integrated into all LLM context (Big5, RIASEC, Schwartz PVQ-21, Spector WLCS; rendered in shared agent context with interpretive guidance)
- [x] **Cover letters per job** — shipped May 13, 2026. `cover_letter` agent in `backend/app/agents/cover_letter.py` following the tailoring pattern. Migration `0025_seed_cover_letter_prompt` adds `jobs.cover_letter_md TEXT NULL` and seeds the `cover_letter` prompt (persona: career marketer in candidate's voice; banned AI-tells list; 4-paragraph structure Hook → Fit → Motivation → CTA; JD keyword mirroring; truthful re-emphasis; ≤350-word cap; body-only output, user adds salutation). `POST /jobs/{id}/cover-letter` + `CoverLetterView.tsx` tab in JobDetail rendered via `MDEditor.Markdown`.
- [ ] Career decision log (which roles pursued, outcomes)
- [ ] Improved assessment with historical context ("you applied to similar roles in the past...")
- [ ] Biweekly review dashboard (response rate, conversion by tier, energy histogram)
- [ ] Token usage and cost tracking per profile (visible to user)
- ~~Admin "Impersonate user" feature~~ — temporary session-swap from AdminProfiles with a clear banner. **Deferred indefinitely (2026-05-13).** Founder testing happens via the admin account directly, which covers the actual need. Original interim workaround (Gmail `+` aliasing) also remains available if a true non-admin perspective is ever required.
- [x] LLM model audit: assess which operations need a frontier model vs. a cheaper/faster one (e.g. classification, CV splitting, job scoring) and route accordingly — **shipped May 16, 2026** (commit `4d3178b`). Migration `0053_prompt_template_model` adds `model` + `thinking_effort` columns to `prompt_templates`; 7 prompts pre-routed to Sonnet 4.6 (`normalize_ad`, `assessment`, `cv_splitter`, `tailoring`, `cover_letter`, `linkedin`, `interview_prep`); 8 prompts get `thinking_effort` for adaptive thinking on the new Opus 4.7 API (high for synthesis prompts, medium/low for the rest). Admin can override per prompt via `/admin/prompts` with no redeploy. Estimated 40-50% LLM cost reduction at current mix — validate post-deploy via `/admin/usage`. Hot-fix `26c71de` also unblocked all six extended-thinking generation paths that were 400ing on Opus 4.7's new adaptive-thinking API shape.

## Phase 3 — Reach (planned)

- [ ] Chrome extension / bookmarklet for one-click job capture
- [ ] LinkedIn summary generator
- [ ] DOCX export
- [ ] Optional: Playwright-based scraping for URL-only ingestion

## Phase 4 — Platform (future)

- [ ] Multi-tenant SaaS mode with subscription billing
- [ ] Waitlist and onboarding flow for external users
- [ ] Team/coach mode: career advisor can view and annotate a user's profile

## Future evaluation — moat opportunities deferred

These features came out of a moat analysis on May 12, 2026. Each is plausibly defensible long-term but unsuitable for near-term execution. Re-evaluate when launch is complete and the first real-user feedback arrives.

- **Adaptive career strategy agent** — detects stagnation, market shifts, missing skills, pivots, comp trajectory drift, burnout signals. *Deferred: needs scheduling infrastructure + behavioural-trigger logic + a meaningfully different prompt from the existing coach.*
- **Longitudinal coaching engine** — scheduled weekly/monthly check-ins delivered via email digest. *Deferred: needs scheduler (Anthropic Agent SDK or simple cron) + trigger logic + a new agent prompt. Natural pairing with the Adaptive strategy item.*
- **Interview intelligence layer (deep)** — company-specific prep memory, mock interview simulator, speech / negotiation coaching. *Deferred: the just-shipped STAR-based prep (`0023`) covers the baseline; deep version is a multi-week build.*
- **Recruiter contact memory** — track recruiter conversations, outreach timing, response patterns per recruiter. *Deferred: extends the jobs CRM into people-CRM territory; valuable but not blocking.*
- **Human + AI hybrid layer** — career-advisor view-and-annotate mode, coach marketplace, expert review. *Deferred: requires user scale + go-to-market for a two-sided workflow. Aligned with the Phase 4 "Team/coach mode" hint above.*
- **AI memory UX layer** — visual timeline of career events + coach sessions + applications, career graph view, explicit "forget this" / "prioritise this goal" controls. *Deferred: frontend-heavy; the editing primitives already exist (Career Base, master CVs, achievement library, etc.) so the data is editable today even without the visual layer.*

## Decided against (May 12, 2026 moat review)

Three ideas were considered and explicitly rejected. Recorded here so they don't get re-proposed without the prior reasoning.

- **Skills timeline / per-question interview outcomes / compensation history per user.** *Per-question outcomes need feedback users won't reliably give and can be demotivating. Comp history adds cognitive load without compounding analytic value at single-user scale. Current memory graph (Career Base, master CVs, achievements, positioning, LinkedIn doc, personality results, coach sessions, jobs) is already deep enough.*
- **Tailored-CV versioning + outcome attribution.** *Attributing interview success to a specific CV version is misleading — CV is one of many factors (timing, network, role-fit, JD parsing, recruiter mood). Building the infrastructure implies a causal claim we can't make honestly.*
- **Cross-user structured data products** (normalised skills ontology, role trajectories, compensation intelligence). *Quality at this category requires curated taxonomy + scale of user data we won't have for years. Out of scope for solo-founder execution.*

## Cloud migration (when moving off NAS)

Target architecture in `docs/11-cloud-architecture.md`. Stack: Vercel (frontend) + Fly.io fra (API) + Supabase eu-central-1 (Postgres + Storage) + AWS Bedrock eu-central-1 (Claude) + AWS KMS (data-key envelope).

Full pre-migration checklist in `docs/12-cloud-migration-checklist.md` — derived from multi-specialist architecture review. Critical items:

- [ ] Split `APP_SECRET` → `SESSION_SECRET` + KMS-wrapped `DATA_ENCRYPTION_KEY`
- [ ] Bedrock SDK swap (fixes EU residency for LLM calls)
- [ ] Sessions table + cookie revocation
- [ ] PgBouncer-aware SQLAlchemy config
- [ ] Schema migration 0016 (indexes, CASCADE, coach_messages split, name constraint)
- [ ] Account deletion endpoint (GDPR Art. 17)
- [ ] Rate limiting on auth + LLM-cost endpoints
- [ ] Staging environment + CI deploy stage
- [ ] DPIA (GDPR Art. 35) + DPAs with all processors

## Solo-founder development setup

Project-level Claude Code configuration is committed at:
- `CLAUDE.md` — stack, conventions, model routing, subagent menu
- `.claude/agents/` — 5 specialists (db-engineer, frontend-dev, prompt-engineer, security-auditor, code-reviewer)
- `.claude/commands/` — 3 slash commands (`/postmortem`, `/decision`, `/ship-check`)
- `.claude/hooks/safety-check.py` — PreToolUse hook blocking secret patterns and force-push to main
- `docs/13-decisions.md` — ADR log

Deferred:
- [ ] Anthropic Agent SDK background jobs (weekly LLM cost summary, nightly prompt audit, on-PR review bot). Pick up after cloud migration.
- [ ] More subagents (devops, qa-tester, product-manager) — add when first need surfaces.
- [ ] Product management cadence templates (weekly review, RICE scoring, user-interview script) — add when first real user feedback arrives.

## Known gaps (not on roadmap yet)

- No automated tests (backend pytest, frontend Playwright e2e)
- No structured logging / observability beyond basic FastAPI logs
- No artifact versioning (tailored CVs overwrite each other)
- No async LLM queue (synchronous calls are fine at personal scale; will need rethinking at SaaS scale)
