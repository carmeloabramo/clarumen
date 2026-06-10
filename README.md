# Clarumen

An AI career strategy platform. Helps professionals develop self-understanding, find strategic direction, and communicate their value — before optimising a CV.

Self-hosted, multi-profile. Runs on Docker. LLM calls use your own Anthropic API key.

## What it does

- **Career Coach** — conversational AI that helps users think through career direction, transitions, and positioning before touching a CV.
- **Career Base** — structured store of professional history: master CVs (three role-type variants), achievement library, positioning document, personality assessments.
- **Job Assessment** — paste a job ad, get a scored match/gap analysis grounded in your career base, with cited evidence and interview talking points.
- **CV Tailoring** — generates a role-specific CV in Markdown, renders to an ATS-friendly PDF.
- **Interview Prep** — likely questions, concerns/mitigations, and suggested stories from your achievement library.
- **Kanban Board** — tracks opportunities from capture through offer.

## Architecture overview

Three containers: `api` (FastAPI), `web` (React SPA behind nginx), `db` (Postgres 16). A one-shot `migrate` container runs Alembic on startup.

See [`docs/01-architecture.md`](docs/01-architecture.md) for the full system diagram and request flows.

## Quick start (local dev)

```bash
git clone https://github.com/wealthyparrot/clarumen.git
cd clarumen
cp .env.example .env
# Edit .env: set SESSION_SECRET + DATA_ENCRYPTION_KEY (openssl rand -hex 32 each), POSTGRES_PASSWORD, RESEND_API_KEY, BASE_URL
docker compose up --build -d
```

Open http://localhost:8080. Register with your email — you'll receive a magic-link to log in.

## Documentation

| Doc | What it covers |
|-----|----------------|
| [`docs/01-architecture.md`](docs/01-architecture.md) | System shape, containers, key request flows |
| [`docs/02-data-model.md`](docs/02-data-model.md) | Database schema, entities, migration workflow |
| [`docs/03-backend.md`](docs/03-backend.md) | FastAPI structure, layers, how to add an endpoint |
| [`docs/04-frontend.md`](docs/04-frontend.md) | React structure, routing, how to add a page |
| [`docs/05-agents.md`](docs/05-agents.md) | LLM agent system — how AI tasks are structured |
| [`docs/06-auth.md`](docs/06-auth.md) | Magic-link auth and two-cookie session model |
| [`docs/07-deployment.md`](docs/07-deployment.md) | Deploy guide: local dev, NAS, TrueNAS Scale |
| [`docs/08-environment.md`](docs/08-environment.md) | All environment variables |
| [`docs/09-roadmap.md`](docs/09-roadmap.md) | Phases and current status |
| [`docs/10-conventions.md`](docs/10-conventions.md) | Code style, naming, commit format |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to set up, branch, and submit changes |

## Stack

- **Backend** — Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic
- **Frontend** — React 18, TypeScript, Vite, Tailwind CSS
- **Database** — Postgres 16
- **LLM** — Anthropic Claude (claude-opus-4-7), with prompt caching for career base assets
- **PDF** — WeasyPrint with two CSS templates (Classic Executive, Modern Minimalist)
- **Email** — Resend (magic-link auth)
- **Deploy** — docker-compose; primary target TrueNAS Scale 24.10

## License

MIT. See [`LICENSE`](LICENSE).
