# Contributing

## Prerequisites

- Docker + Docker Compose
- Python 3.13 (for local backend dev without Docker)
- Node 20+ (for local frontend dev without Docker)

## First-time setup

```bash
git clone https://github.com/carmeloabramo/clarumen.git
cd clarumen
cp .env.example .env
# Fill in SESSION_SECRET, DATA_ENCRYPTION_KEY, an LLM key and BASE_URL
# (see docs/32-self-hosting.md and docs/08-environment.md)
docker compose up --build -d
```

The app runs at http://localhost:8080. Migrations run automatically on startup.

## Development workflow

### Backend changes

```bash
cd backend
uv sync --extra dev          # installs exactly what uv.lock pins
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

> **Install from `uv.lock`, not a fresh resolve.** `pip install -e ".[dev]"` re-resolves
> against the floor-only constraints in `pyproject.toml`, so your local versions drift from
> CI's and production's. That is not hypothetical: on 2026-08-21 a docs-only deploy pulled
> `anthropic` 0.122 → 1.0.0 and took every LLM call down, and a green local suite then failed
> in CI for the same reason. `uv sync` installs exactly what the lock pins.


Swagger UI at http://localhost:8000/docs.

### Frontend changes

```bash
cd frontend
npm install
npm run dev   # Vite dev server at http://localhost:5173
```

Vite proxies `/api/*` to `http://localhost:8000`.

### Database migrations

```bash
cd backend
alembic revision --autogenerate -m "describe_change"
# Review the generated file in alembic/versions/
alembic upgrade head
```

## Code style

See [`docs/10-conventions.md`](docs/10-conventions.md) for naming, formatting, and git commit format.

Run linters before committing:
```bash
# Backend
ruff check backend/ && ruff format backend/

# Frontend
cd frontend && npm run lint
```

## Submitting changes

1. Branch from `main`: `git checkout -b feat/my-change`
2. Make changes, commit with conventional commit messages
3. Open a pull request against `main`
4. CI will build the Docker images — check it passes before requesting review

## Architecture guidance

Before adding a feature, read:
- [`docs/01-architecture.md`](docs/01-architecture.md) — understand the system shape
- [`docs/03-backend.md`](docs/03-backend.md) or [`docs/04-frontend.md`](docs/04-frontend.md) — understand where new code belongs
- [`docs/05-agents.md`](docs/05-agents.md) — if the feature involves an LLM call

## Community

Please read the [code of conduct](CODE_OF_CONDUCT.md). Report security problems
privately, as described in [SECURITY.md](SECURITY.md), never in a public issue.
