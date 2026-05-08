# Job Applier

Self-hosted, multi-profile web app to track and apply to jobs. Captures a job ad, runs LLM-powered fit assessment and CV tailoring, and tracks each opportunity through a kanban funnel.

See `specs.md` for the full specification and `implementation_plan.md` for the phased build plan.

## Stack

- Backend: FastAPI (Python 3.12) + SQLAlchemy 2.0 + Alembic
- Frontend: React + Vite + TypeScript + Tailwind, drag-drop via `@dnd-kit`
- DB: Postgres 16
- LLM: Anthropic Claude (Opus 4.7) — API key per profile, encrypted at rest
- PDF: WeasyPrint with two CSS templates
- Deploy: docker-compose, target TrueNAS Scale 24.10

## Quickstart (local dev)

```bash
cp .env.example .env
# Set APP_SECRET to a 32-byte random hex (PowerShell):
#   -join ((1..32) | %{ '{0:x2}' -f (Get-Random -Max 256) })
# Or (bash): python -c "import secrets; print(secrets.token_hex(32))"

docker compose up --build -d
```

Open http://localhost:8080. Health: http://localhost:8080/api/health.

First run:
1. Click "Create new profile" — name, avatar, paste your Anthropic API key.
2. Optionally paste your existing CV — the wizard splits it into 3 master variants.
3. Edit the strategy library: master CVs, achievement library, positioning doc, prompt templates.
4. Add a job from the board, then run Assess → Tailor → Render PDF.

## Deploy on TrueNAS Scale 24.10

1. Create a dataset, e.g. `tank/apps/job-applier`, with subdirectories:
   - `postgres/` `pdfs/` `backups/`
2. Clone the repo onto the TrueNAS box (Apps → Custom App → Compose, or via SSH).
3. Copy `.env.example` → `.env`. Set `APP_SECRET`, `POSTGRES_PASSWORD`, `DATA_ROOT=/mnt/tank/apps/job-applier`.
4. Start with the TrueNAS overlay:

```bash
docker compose -f docker-compose.yml -f docker-compose.truenas.yml up -d --build
```

5. Reverse-proxy on the TrueNAS host or your existing nginx/Traefik to expose 8080 with TLS + auth.

### Backups

`backup` service runs nightly at 03:15 UTC: `pg_dump` + `tar` of `/data/pdfs` into `/data/backups/` (or `${DATA_ROOT}/backups/` on TrueNAS). Retention: 14 days.

Restore:
```bash
./scripts/restore.sh data/backups/db-20260508-031500.sql.gz
```

### Upgrade

```bash
git pull
docker compose up -d --build
```

Migrations run automatically via the `migrate` service before the API starts.

## Security

The app has **no built-in user authentication** beyond a profile picker. Profiles are not password-protected — anyone reaching the URL can pick any profile.

**Do not expose to the public internet.** Mitigations:
- Reverse-proxy with auth: Authelia, Authentik, oauth2-proxy.
- Or restrict access to a private network: Tailscale, VPN, or a TrueNAS-only VLAN.

API keys (Anthropic) are encrypted at rest with AES-GCM using a key derived from `APP_SECRET`. Rotating `APP_SECRET` invalidates all stored keys — re-enter them per profile after rotation.

## Project layout

```
job-applier/
  backend/        FastAPI + Alembic
    app/api/      profiles, strategy, jobs, health
    app/models/   profile, strategy, job
    app/services/ llm, pdf, crypto, session, rate_limit, seed
    app/schemas/  pydantic schemas (assessment, ...)
    app/templates/cv/  CSS templates for PDF rendering
  frontend/       React + Vite + TS
    src/pages/    ProfilePicker, CreateProfile, KanbanBoard, JobDetail, StrategyLibrary
    src/components/  Layout, AddJobModal, AssessmentView, TailoringView, ...
  backup/         nightly pg_dump + pdfs tar
  scripts/        restore.sh
  data/           local persistent volumes (gitignored)
  docker-compose.yml
  docker-compose.truenas.yml
  specs.md        full spec
  implementation_plan.md   phased plan
```

## Status

All milestones M0-M6 implemented. Run-time verification of the LLM and PDF pipelines requires a real Anthropic API key and a Linux Docker host (WeasyPrint relies on system fonts/cairo).

## Roadmap

See `specs.md` §13. Notable v1.x candidates: token cost tracking, biweekly review dashboard, browser extension for one-click capture, optional Playwright scraping for non-LinkedIn sources.
