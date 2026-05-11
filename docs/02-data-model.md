# Data Model

Postgres 16. Schema managed with Alembic. ORM: SQLAlchemy 2.0.

## Entity overview

```
accounts ──< profiles ──< jobs ──< job_events
    │              │
    │         master_cvs
    │         achievements
    │         positioning_docs
    │         prompt_templates
    │
magic_tokens (auth — linked to accounts)
platform_config (admin settings)
usage_logs (LLM cost tracking)
```

## Tables

### `accounts`
One row per email address. Created on first magic-link request.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `email` | VARCHAR(255) UNIQUE | |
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
| `avatar` | VARCHAR | Emoji or initials |
| `llm_api_key_encrypted` | TEXT | AES-GCM encrypted Anthropic API key |
| `created_at` | TIMESTAMPTZ | |

### `jobs`
One row per tracked job opportunity.

Key columns: `title`, `company`, `location`, `source_url`, `raw_text`, `normalized_json` (JSONB), `status` (enum: `to_assess / applied / interview / offer / rejected`), `fit_score`, `tier`, `energy_rating`, `tailored_cv_md`, `tailored_cv_pdf_path`, `assessment_json` (JSONB), `interview_prep_md`, `notes`, `applied_at`, `rejected_at`.

### `job_events`
Audit trail of status changes and LLM calls on a job.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `job_id` | UUID FK → jobs | |
| `event_type` | VARCHAR | e.g. `status_change`, `assessed`, `tailored` |
| `payload_json` | JSONB | Event-specific data |
| `created_at` | TIMESTAMPTZ | |

### Strategy assets (all linked to `profile_id`)

| Table | Purpose |
|-------|---------|
| `master_cvs` | Up to 3 per profile, one per variant (`transformation / systems / product`) |
| `achievements` | Structured achievement library (situation / action / impact / bullets) |
| `positioning_docs` | One per profile — free-text positioning statement |
| `prompt_templates` | Editable LLM prompt templates per task kind |

### `platform_config`
Key-value admin settings (e.g. per-profile spending limits, feature flags). Managed via the admin UI.

### `usage_logs`
Per-LLM-call log: model, input tokens, output tokens, cost estimate, profile, task type.

## Migration workflow

Migrations live in `backend/alembic/versions/`. Numbered sequentially: `0001_init` through `0014_auth`.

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
