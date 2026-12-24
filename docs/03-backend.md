# Backend

> **Historical context.** Until January 2027 Clarumen also ran as a hosted
> service on Render and Cloudflare Pages, with AWS SES for mail and AWS Bedrock,
> later OpenRouter EU, for the LLM. That setup is retired. Clarumen is now
> self-hosted only: see [32-self-hosting.md](32-self-hosting.md). Passages
> below that describe Render, Cloudflare, Bedrock, SES or a production service
> are kept as a record of how it ran, not as current instructions.

FastAPI application. Entry point: `backend/app/main.py`.

## Directory layout

```
backend/
├── app/
│   ├── main.py          # App factory, middleware, router registration
│   ├── worker.py        # Assessment worker entrypoint (python -m app.worker) — claim→execute loops + lease reaper
│   ├── config.py        # Settings (env-driven), incl. queue/worker concurrency + timing
│   ├── db.py            # SQLAlchemy engine + session factory
│   ├── api/             # HTTP route handlers (thin layer — call services/agents)
│   │   ├── accounts.py  # /api/accounts/me — account-level routes (email change, deletion)
│   │   ├── admin.py     # /api/admin — usage, analytics, moderation (api-writes/output-flags/spend-anomalies/refusals + safe/unsafe labels for guardrail feedback), platform settings, prompts (+ versions/revert/usage panel), health snapshot (DB ping, queue/worker, LLM 24h, spend, usage, safety counts)
│   │   ├── auth.py      # /api/auth — magic-link login flow
│   │   ├── background.py # CRUD for structured background entities (Education, Credentials, …)
│   │   ├── career_base.py
│   │   ├── coach.py     # /api/coach — career coaching sessions (SSE streaming)
│   │   ├── deps.py      # Shared FastAPI dependencies (auth, DB session)
│   │   ├── feedback.py  # /api/feedback — in-app feedback submissions
│   │   ├── funnel.py    # Funnel-event ingress (product analytics)
│   │   ├── health.py    # /api/health
│   │   ├── jobs.py      # /api/jobs — capture, assess (enqueue), tailor, render PDF
│   │   ├── mock_interview.py # Mock-interview API (text-only MVP)
│   │   ├── personality.py
│   │   └── strategy.py  # /api/strategy — master CVs, achievements, positioning, prompts
│   ├── models/          # SQLAlchemy ORM models (one file per entity group)
│   │   ├── account.py   # Account, MagicToken, EmailChangeToken
│   │   ├── achievement.py
│   │   ├── api_write_flag.py    # APIWriteFlag — injection-filter flags on API writes
│   │   ├── assessment_queue.py  # AssessmentQueue — durable work-queue rows
│   │   ├── auth_event.py        # AuthEvent — auth audit trail
│   │   ├── auth_session.py      # AuthSession — DB-backed sessions
│   │   ├── background.py        # Education, Credential, Volunteering, Publication, Patent, Interest
│   │   ├── career_role.py
│   │   ├── coach_extraction.py  # CoachExtractionProposal
│   │   ├── coach_memory.py
│   │   ├── coach_session.py
│   │   ├── event.py             # Event — product-analytics rows
│   │   ├── feedback.py
│   │   ├── job.py               # Job, JobEvent
│   │   ├── linkedin_profile.py
│   │   ├── mock_interview.py    # MockInterviewSession, MockInterviewTurn
│   │   ├── moderation_label.py  # ModerationLabel — admin safe/unsafe verdicts (guardrail feedback corpus)
│   │   ├── mood.py              # MoodLog
│   │   ├── platform.py          # PlatformConfig
│   │   ├── reflection.py        # WeeklyReflection
│   │   ├── refusal.py           # AgentRefusal — abuse-prevention telemetry (+ prior_assistant_turn / coach_session_id, 0171)
│   │   ├── strategy.py          # MasterCV, CareerBrief, AchievementDoc, PositioningDoc, LinkedInDoc, CareerBaseDoc, PersonalityResult, PromptTemplate(+Version)
│   │   └── usage.py             # LLMUsage
│   ├── schemas/         # Pydantic request/response models
│   │   └── assessment.py
│   ├── agents/          # LLM task implementations (see docs/05-agents.md)
│   │   ├── __init__.py  # Shared infra: call() / call_stream(), budget gate, usage logging, prompt-template cache
│   │   ├── assessor.py
│   │   ├── career_brief.py      # Career Direction Brief composer
│   │   ├── classifier.py
│   │   ├── coach.py
│   │   ├── coach_extractor.py   # Structured proposals from coach sessions (roles/achievements/positioning)
│   │   ├── coach_memory.py      # Rolling coach memory compaction (Haiku)
│   │   ├── cover_letter.py
│   │   ├── cv_composer.py       # Master CV composer
│   │   ├── cv_splitter.py
│   │   ├── enrich.py
│   │   ├── interview.py         # Interview prep notes
│   │   ├── interview_mock.py    # Mock-interview turn agent
│   │   ├── linkedin.py
│   │   ├── normalizer.py
│   │   ├── pricing.py           # Model pricing table (cents per Mtok)
│   │   ├── role_summary_restructurer.py # Free-flow role summary → bullets (Haiku, pinned)
│   │   ├── safety.py            # Distress detection pre-pass (Haiku, bypasses call())
│   │   ├── tailoring.py
│   │   └── topic_classifier.py  # On-topic guard for coach chat (Haiku, bypasses call())
│   ├── cron.py          # `python -m app.cron` — Render Cron entrypoint (retention
│   │                   #   sweep + rate-limit reaper). Gated off in the worker by
│   │                   #   RETENTION_IN_WORKER=false so it runs in exactly one place.
│   ├── services/        # Non-LLM business logic and integrations
│   │   ├── agent_refusals.py    # Best-effort refusal logger
│   │   ├── moderation_labels.py # create_label/list_labels — capture admin verdicts as guardrail training data
│   │   ├── analytics.py         # Product-analytics event recording
│   │   ├── assessment_queue.py  # Durable Postgres work queue (enqueue/claim/finalize/reap, SKIP LOCKED)
│   │   ├── assessment_runner.py # Runs one claimed assessment to a terminal job state (staged writes)
│   │   ├── budget.py            # LLM spend circuit breaker — checked before every agent call
│   │   ├── career_render.py
│   │   ├── coach_config.py      # Typed accessor for coach platform-config values
│   │   ├── crypto.py            # AES-GCM encryption for data at rest
│   │   ├── cv_header.py         # Deterministic CV contact header from structured profile
│   │   ├── funnel.py            # Funnel aggregation helper
│   │   ├── injection_filter.py  # API-write injection-pattern filter (flag-don't-block)
│   │   ├── mailer.py            # Resend integration — magic-link + email-change mails (HTML inline, no templates)
│   │   ├── match_score.py       # Numeric ATS match score derivation
│   │   ├── output_filter.py     # LLM-output post-validation filter (flag-don't-block)
│   │   ├── pdf.py               # Markdown CV / cover letter → PDF (WeasyPrint) and DOCX (pandoc subprocess)
│   │   ├── prompt_usage.py      # Hand-authored kind→where-used registry for the /admin/prompts panel
│   │   ├── quotas.py            # Quota model helpers (pricing-tier foundation)
│   │   ├── rate_limit.py        # Postgres-backed shared limiter (rate_limit_counters,
│   │   │                        #   migration 0191). Was in-memory deques — each process
│   │   │                        #   granted the full quota once web/worker/cron split.
│   │   ├── storage.py           # LocalStorage | S3Storage behind get_storage(). Keys are
│   │   │                        #   {account_id}/{filename}, so GDPR erasure is one
│   │   │                        #   delete_prefix(). R2 in prod, filesystem in dev.
│   │   ├── url_fetch.py         # Job-ad URL extraction behind an SSRF guard; JSON-LD →
│   │   │                        #   readability, + Workday/Greenhouse/Lever/Ashby adapters
│   │   ├── seed.py              # Default content seeded on first signup (DEFAULT_PROMPTS is bootstrap-only — see CLAUDE.md)
│   │   ├── session.py           # Signed cookie carries an opaque session_id → auth_sessions row
│   └── templates/       # CSS/HTML for PDF rendering (email HTML lives inline in services/mailer.py)
│       └── cv/
├── alembic/
│   ├── versions/        # Migration files (0001_init … 0192_safety_distress_v4_calibration;
│   │                   #   current head is authoritative in docs/02-data-model.md)
│   └── env.py
├── alembic.ini
├── pyproject.toml
└── Dockerfile
```

## Layers

The backend has three distinct layers. Keep them separate:

| Layer | Location | Responsibility |
|-------|----------|----------------|
| **API** | `app/api/` | HTTP: parse request, call service/agent, return response. No business logic. |
| **Agents / Services** | `app/agents/`, `app/services/` | Business logic, LLM calls, external integrations. No HTTP concepts. |
| **Models** | `app/models/` | ORM definitions only. No logic. |

## Shared dependencies (`deps.py`)

All route handlers get DB sessions and auth context through FastAPI's dependency injection. The `ja_session` cookie resolves to a DB-backed `AuthSession` row (there is no separate profile cookie — profiles were collapsed into accounts in Phase 1.8, migration 0033):

```python
def current_account_id(...) -> UUID:        # resolve ja_session cookie → account_id
def current_account(...) -> Account: ...    # same, but returns the loaded Account
def current_session(...) -> AuthSession: ...# full session row (for logout / session mgmt)
def require_admin(...) -> UUID: ...         # admin-gated routes
def require_admin_account(...) -> Account: ...  # admin-gated, returns the loaded Account
def require_active_subscription(...) -> UUID: ...
def require_plan(*tiers): ...               # dependency factory — membership in one of *tiers
```

Any route that needs auth uses `Depends(current_account_id)` (or one of the stricter variants). Never read cookies directly in route handlers.

## Adding an endpoint

1. Choose the right router in `app/api/`. If it's a new domain, create a new file and register it in `main.py`.
2. Write the route handler — keep it thin. Parse inputs, call a service/agent, return a response schema.
3. Put business logic in `app/services/` or `app/agents/`.
4. Add Pydantic request/response schemas in `app/schemas/` if the shape is non-trivial.
5. If you need a new table, write an Alembic migration (see [`02-data-model.md`](./02-data-model.md)).

## Postgres-only constructs

The product targets Postgres 16 in dev and prod. A handful of endpoints use Postgres-only SQL — `date_trunc`, `INTERVAL`, `::date` casts, JSONB operators. Currently this includes `GET /admin/analytics` (raw-SQL CTE for the weekly-cohort funnel in `backend/app/api/admin.py`). Any future SQLite-based test fixture must skip or mock these endpoints — they will not run against SQLite. Mark such endpoints with a short comment at the SQL block ("Postgres-specific; fine — we target Postgres 16") so the next contributor sees the intent before reaching for portable SQL.

## Running locally (without Docker)

```bash
cd backend
uv sync --extra dev          # installs exactly what uv.lock pins
source .venv/bin/activate    # or .venv\Scripts\activate on Windows
# Set env vars (copy from .env.example, point DB_URL at a local Postgres)
uvicorn app.main:app --reload --port 8000
```

> **Install from `uv.lock`, not a fresh resolve.** `pip install -e ".[dev]"` re-resolves
> against the floor-only constraints in `pyproject.toml`, so your local versions drift from
> CI's and production's. That is not hypothetical: on 2026-08-21 a docs-only deploy pulled
> `anthropic` 0.122 → 1.0.0 and took every LLM call down, and a green local suite then failed
> in CI for the same reason. `uv sync` installs exactly what the lock pins.


API docs available at http://localhost:8000/docs (Swagger UI).
