# Job Applier

Self-hosted, multi-profile web app to track and apply to jobs. Captures a job ad, runs LLM-powered fit assessment and CV tailoring, and tracks each opportunity through a kanban funnel.

See `specs.md` for the full specification and `implementation_plan.md` for the phased build plan.

## Stack

- Backend: FastAPI (Python 3.12) + SQLAlchemy 2.0 + Alembic
- Frontend: React + Vite + TypeScript + Tailwind
- DB: Postgres 16
- LLM: Anthropic Claude (Opus 4.7) — API key per profile, encrypted at rest
- Deploy: docker-compose, target TrueNAS Scale 24.10

## Quickstart (local dev)

```bash
cp .env.example .env
# edit .env: at minimum set APP_SECRET to a 32-byte random hex string
# python -c "import secrets; print(secrets.token_hex(32))"

docker compose up --build
```

Open http://localhost:8080. Health check: http://localhost:8080/api/health.

## Project layout

```
job-applier/
  backend/        FastAPI app + Alembic migrations
  frontend/       React + Vite + TS app
  data/           Local persistent volumes (gitignored)
  docker-compose.yml
  specs.md
  implementation_plan.md
```

## Status

Milestone 0 (scaffold). See `implementation_plan.md`.

## Security note

The app has no built-in authentication beyond a profile picker. **Do not expose to the public internet.** Use behind a reverse proxy with auth (Authelia, Authentik) or restrict access via Tailscale / VPN.
