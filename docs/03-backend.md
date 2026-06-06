# Backend

FastAPI application. Entry point: `backend/app/main.py`.

## Directory layout

```
backend/
├── app/
│   ├── main.py          # App factory, middleware, router registration
│   ├── worker.py        # Assessment worker entrypoint (python -m app.worker) — claim→execute loops + lease reaper
│   ├── db.py            # SQLAlchemy engine + session factory
│   ├── api/             # HTTP route handlers (thin layer — call services/agents)
│   │   ├── auth.py      # /api/auth — magic-link login flow
│   │   ├── profiles.py  # /api/profiles — CRUD, profile switching
│   │   ├── jobs.py      # /api/jobs — capture, assess, tailor, render PDF
│   │   ├── strategy.py  # /api/strategy — master CVs, achievements, positioning, prompts
│   │   ├── career_base.py
│   │   ├── coach.py     # /api/coach — career coaching sessions
│   │   ├── personality.py
│   │   ├── admin.py     # /api/admin — usage, platform settings, prompts (+ versions/revert), feedback (restricted)
│   │   ├── feedback.py  # /api/feedback — in-app feedback submissions
│   │   ├── health.py    # /api/health
│   │   └── deps.py      # Shared FastAPI dependencies (auth, DB session)
│   ├── models/          # SQLAlchemy ORM models (one file per entity group)
│   │   ├── account.py   # Account, MagicToken
│   │   ├── profile.py   # Profile
│   │   ├── job.py       # Job, JobEvent
│   │   ├── strategy.py  # MasterCV, Achievement, PositioningDoc, PromptTemplate, PromptTemplateVersion
│   │   ├── platform.py  # PlatformConfig
│   │   └── usage.py     # UsageLog
│   ├── schemas/         # Pydantic request/response models
│   │   └── assessment.py
│   ├── agents/          # LLM task implementations (see docs/05-agents.md)
│   │   ├── assessor.py
│   │   ├── tailoring.py
│   │   ├── interview.py
│   │   ├── coach.py
│   │   ├── classifier.py
│   │   ├── normalizer.py
│   │   ├── enrich.py
│   │   ├── pricing.py
│   │   ├── linkedin.py
│   │   ├── cv_splitter.py
│   │   └── safety.py
│   ├── services/        # Non-LLM business logic and integrations
│   │   ├── session.py   # Cookie creation/validation (itsdangerous)
│   │   ├── mailer.py    # Resend integration — sends magic-link emails
│   │   ├── crypto.py    # AES-GCM encryption for API keys at rest
│   │   ├── pdf.py       # WeasyPrint wrapper
│   │   ├── rate_limit.py
│   │   ├── assessment_queue.py  # Durable Postgres work queue (enqueue/claim/finalize/reap, SKIP LOCKED)
│   │   ├── budget.py    # Per-profile LLM cost tracking
│   │   └── seed.py      # Default prompt templates seeded on profile creation
│   └── templates/       # Jinja2 email templates + CSS for PDF rendering
│       ├── email/
│       └── cv/
├── alembic/
│   ├── versions/        # Migration files (0001_init … 0014_auth)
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

All route handlers get DB sessions and auth context through FastAPI's dependency injection:

```python
# Current account (from account_session cookie)
def current_account(db, request) -> Account: ...

# Current active profile (from profile_session cookie, validated against account)
def current_profile(account, db) -> Profile: ...
```

Any route that needs auth uses `Depends(current_account)` or `Depends(current_profile)`. Never read cookies directly in route handlers.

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
python -m venv .venv && source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -e ".[dev]"
# Set env vars (copy from .env.example, point DB_URL at a local Postgres)
uvicorn app.main:app --reload --port 8000
```

API docs available at http://localhost:8000/docs (Swagger UI).
