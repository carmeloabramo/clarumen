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
- [x] Improved career coach UX (session persistence, resume after refresh, typing indicator)

## Phase 1.5 — Visual lift + product analytics (near-term)

Before opening the password gate.

- [x] Visual refresh with shadcn/ui — 19 primitives installed; every page converted (Layout, Home, CareerCoach, CareerBase, PersonalityTests, StrategyLibrary, KanbanBoard, JobDetail + sub-views, Settings, Onboarding, Login, VerifyMagicLink, ProfilePicker, CreateProfile, Landing, Billing, PasswordGate, all 5 admin pages). Brand teal mapped to CSS variables. Dark mode wired via next-themes (light/dark/system toggle in header). MDEditor + TipTap follow theme. Old Toast.tsx replaced by sonner.
- [ ] Tremor for dashboard surfaces (KPI cards, charts) — optional; current shadcn Card-based KPIs already look polished. Add when biweekly review dashboard (Phase 2) ships.
- [ ] Product analytics via PostHog Cloud EU — funnel (landing → signup → first profile → first job → first coach session → second visit), cohort retention, feature flags. GDPR-clean, DPA available.
- [ ] Revenue analytics: rely on Stripe's built-in dashboard (MRR, churn, ARPU) once billing ships in Phase 2
- [ ] Multi-language support (EN + IT + ES + FR) via `react-i18next`
  - `accounts.preferred_language` selected at signup, editable in Settings
  - Translated magic-link emails (Resend)
  - LLM agents read `preferred_language` and respond in that language (coaching, assessments)
  - Single canonical Career Base / Master CV — Claude translates per target job language at tailoring time
  - `jobs.detected_language` auto-detected on ingest; tailored CV defaults to job language (overrideable)

## Phase 1.6 — Trust, safety, feedback (near-term)

Before public launch. These protect the LLM budget and create the user feedback loop.

- [ ] **In-app feedback widget**: floating "Feedback" button in Layout opens a Dialog with: type (bug / idea / praise / question), free-text, optional email. POST to `/feedback` endpoint → new `feedback` table → visible in Admin under a new "Feedback" tab. Faster than email, lower friction than mailto. Half a day of work.
- [ ] **Coach chat off-topic guardrails** — block jailbreak / generic chatbot abuse:
  - Hard system-prompt rule: "Politely decline anything not related to the user's career or wellbeing."
  - Pre-turn classifier (cheap Haiku call ~[amount]) — if off-topic, return canned refusal without invoking Opus.
  - Per-session message cap (default 50 turns; configurable in admin).
  - Per-message input length cap (e.g. 4k chars).
  - Per-profile daily token cap already exists — surface gracefully in the UI.
- [ ] **Prompt audit — domain-expert rewrite** across all agents. Move `COACH_SYSTEM` from hardcoded into `PromptTemplate` table. Rewrite each prompt against domain best practice:
  - **Coach**: senior career coach + ICF coaching competencies + GROW model + motivational interviewing techniques (open questions, reflection, affirmation). Currently solid but generic.
  - **Assessor**: structured-interview rubric, evidence-based hiring practice, behavioural-question framework.
  - **Tailoring**: ATS optimisation best practice, truthful re-emphasis principle (already core), industry-specific keyword density.
  - **Interview prep**: STAR method, common behavioural question taxonomy by seniority.
  - **Normalizer**: explicit schema validation, no inference of fields not present.
  - **CV splitter**: vocational psychology framing (RIASEC themes), avoid manufacturing role types not present in the source.
  - Add prompt versioning to `PromptTemplate` so changes are reversible.
- [ ] **Customer support tooling decision** — when support volume crosses ~50 users, evaluate Plain.com vs HelpScout vs Crisp. Until then `hello@clarumen.com` mailto + admin Feedback tab is enough. Documented in `docs/11-cloud-architecture.md`.

## Pre-launch checklist (before removing password gate)

- [x] Rotate any API keys exposed during development (Anthropic, Resend)
- [x] DB rename: `jobapplier` → `clarumen`
- [ ] Verify magic-link emails arrive From "Clarumen &lt;noreply@example.com&gt;" on a fresh account
- [ ] Walk the full signup → onboarding → home flow on a clean browser
- [ ] Confirm `/billing` mailto CTA goes to the right address
- [ ] Remove `VITE_SITE_PASSWORD` GitHub Actions secret and push → public access open

## Phase 2 — Career Intelligence (planned)

The compounding layer. The longer a user engages, the better the advice.

- [x] Personality assessments integrated into all LLM context (Big5, RIASEC, Schwartz PVQ-21, Spector WLCS; rendered in shared agent context with interpretive guidance)
- [ ] Career decision log (which roles pursued, outcomes)
- [ ] Improved assessment with historical context ("you applied to similar roles in the past...")
- [ ] Biweekly review dashboard (response rate, conversion by tier, energy histogram)
- [ ] Token usage and cost tracking per profile (visible to user)
- [ ] Admin "Impersonate user" feature — temporary session-swap from AdminProfiles with a clear banner. Lets admin test billing/subscription flows that bypass admin privileges. Interim workaround: sign up a separate test account via Gmail `+` aliasing.
- [ ] LLM model audit: assess which operations need a frontier model vs. a cheaper/faster one (e.g. classification, CV splitting, job scoring) and route accordingly

## Phase 3 — Reach (planned)

- [ ] Chrome extension / bookmarklet for one-click job capture
- [ ] LinkedIn summary generator
- [ ] DOCX export
- [ ] Optional: Playwright-based scraping for URL-only ingestion

## Phase 4 — Platform (future)

- [ ] Multi-tenant SaaS mode with subscription billing
- [ ] Waitlist and onboarding flow for external users
- [ ] Team/coach mode: career advisor can view and annotate a user's profile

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

## Known gaps (not on roadmap yet)

- No automated tests (backend pytest, frontend Playwright e2e)
- No structured logging / observability beyond basic FastAPI logs
- No artifact versioning (tailored CVs overwrite each other)
- No async LLM queue (synchronous calls are fine at personal scale; will need rethinking at SaaS scale)
