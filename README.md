# Clarumen

An AI career strategy platform. Helps professionals build self-understanding, find strategic
direction, and communicate their value — before optimising a CV.

Live at **[clarumen.com](https://clarumen.com)**. Signup is invite-gated.

> Most career tools model the problem as `Person → Resume → Job`. Clarumen models it as
> `Person → Self-understanding → Direction → Positioning → Narrative → Resume`. The CV is the
> last artifact of a strategic process, not the product. See [`PRODUCT.md`](PRODUCT.md).

This is a private, commercial codebase. It is not open source and there is no self-hosted
edition — see [License](#license).

## What it does

**Understand yourself**

- **Career Coach** — a conversational coach that helps users think through direction,
  transitions and positioning. Streams over SSE, moves through GROW stages, and can
  synthesise a session into durable artifacts. Carries memory across sessions, proposes
  extractions back into the Career Base for review, and tracks commitments.
- **Personality assessments** — Big Five, RIASEC interests, work importance, and work agency.
  Results feed every downstream agent as context.
- **Home** — mood check-in (consent-gated), weekly reflection, and an activity feed.

**Build the base**

- **Career Base** — structured professional history: roles, education, credentials,
  volunteering, publications, patents and interests. Import from an uploaded file or pasted
  text; the parse is LLM-assisted and fully editable afterwards.
- **Strategy Library** — three master-CV slots (one per role type), an achievement library,
  a positioning document, a LinkedIn profile, and a generated career brief.

**Execute**

- **Job Assessment** — paste a job ad and get a scored match/gap analysis grounded in the
  career base, with cited evidence and interview talking points. Runs asynchronously on a
  queue, so the request returns immediately and the UI polls.
- **CV Tailoring** — generates a role-specific CV in Markdown, rendered to an ATS-friendly
  PDF or DOCX.
- **Cover Letters** — same pipeline, same export formats.
- **Interview Prep** and **Mock Interview** — likely questions, concerns and mitigations,
  suggested stories from the achievement library, then a practice loop.
- **Situational programs** — guided flows for deciding between offers, arguing for a
  promotion, negotiating salary, and testing role fit.
- **Kanban board** — tracks opportunities from capture through offer.

**Operate**

- **Admin control plane** — prompt editing with version history and revert, account and plan
  management, per-account LLM usage and cost rollups, funnel and analytics, moderation
  queues, invite codes, leads, feedback, and service health.
- **Localised** in English, Italian, Spanish and French. The interface language is detected
  from the browser and then pinned to the account; CV language is tracked separately, since
  users often want an interface in one language and a CV in another.

## Production

Everything deploys from `main` — a merge ships to production. There is no staging.

```
clarumen.com          → Cloudflare Pages (React SPA)
api.clarumen.com      → Render · clarumen-api (FastAPI, Frankfurt)
                        ├── Render Postgres 16    — data, job queue, rate limiter
                        └── Cloudflare R2 (EU)    — rendered PDFs and DOCX

Render · clarumen-worker  — drains the assessment queue, reaps expired leases
Render · clarumen-cron    — daily retention + rate-limit sweep, 03:00 UTC

external:  OpenRouter EU (Claude)  ·  Amazon SES eu-central-1  ·  Sentry (EU)
```

All three Render services run the **same image** (`backend/Dockerfile`), differing only by
command. Migrations run as the API's `preDeployCommand`, not as a separate container.

There is no Redis: the job queue, the rate limiter and the session store all live in
Postgres. Topology, DNS and rollback are documented in
[`docs/07-deployment.md`](docs/07-deployment.md).

## Local development

The docker-compose stack is the **development environment**. It is not a deployment target
and is not supported as one.

```bash
git clone https://github.com/carmeloabramo/clarumen.git
cd clarumen
cp .env.example .env
# Edit .env: SESSION_SECRET + DATA_ENCRYPTION_KEY (openssl rand -hex 32 each),
# POSTGRES_PASSWORD, and ANTHROPIC_API_KEY for the direct-API dev path.
docker compose up --build -d
```

Open http://localhost:8080 and register with your email. The invite gate is off by default
locally, so no code is needed. You do not need an email provider either: with
`RESEND_API_KEY` unset the mailer logs the magic link instead of sending it —

```bash
docker compose logs api | grep "magic link would be"
```

Five containers: `db`, a one-shot `migrate`, `api`, `worker`, and `web`. Locally the LLM
calls go to the Anthropic API directly (`LLM_PROVIDER=anthropic`); production uses OpenRouter's EU endpoint.

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for branch and commit conventions.

## Documentation

| # | Doc | Read when you need to… |
|---|-----|------------------------|
| 01 | [Architecture](docs/01-architecture.md) | Understand the system shape end-to-end |
| 02 | [Data model](docs/02-data-model.md) | Navigate the schema or write a migration |
| 03 | [Backend](docs/03-backend.md) | Add an endpoint, service, or agent |
| 04 | [Frontend](docs/04-frontend.md) | Add a page or component |
| 05 | [Agents](docs/05-agents.md) | Understand or modify an LLM task |
| 06 | [Auth](docs/06-auth.md) | Understand the login flow or session model |
| 07 | [Deployment](docs/07-deployment.md) | **Production topology** — what runs where, DNS, rollback |
| 08 | [Environment](docs/08-environment.md) | Find what an env var does |
| 09 | [Roadmap](docs/09-roadmap.md) | See what is built and what is open |
| 10 | [Conventions](docs/10-conventions.md) | Follow existing code and git style |
| 13 | [Decisions](docs/13-decisions.md) | Find out *why* something is the way it is |
| 14 | [Pricing](docs/14-pricing.md) | Tiers, quotas, unit economics |
| 16 | [CV golden rules](docs/16-cv-golden-rules.md) | The CV quality rubric |
| 17 | [EU AI Act](docs/17-eu-ai-act-assessment.md) | Risk tier and Art. 50 transparency |
| 18 | [DPIA](docs/18-dpia-draft.md) | GDPR Art. 35 — **draft, no counsel engaged** |
| — | [Migration status](docs/cloud-migration-status.md) | Live cloud-migration record and open items |

Full index, including dated snapshots and superseded documents, in
[`docs/README.md`](docs/README.md). Start with `docs/13-decisions.md` when you need the
rationale behind a design choice.

## Stack

- **Backend** — Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic
- **Frontend** — React 18, TypeScript 5.7 (strict), Vite 6, Tailwind CSS, shadcn/ui
- **Database** — Postgres 16, which also backs the job queue, rate limiter and sessions
- **LLM** — Claude Haiku 5.5 and Sonnet 5.5 via OpenRouter's EU endpoint (zero-retention
  endpoints only; Bedrock EU kept as rollback). Every prompt is pinned to one of the two. Models and prompts are stored per agent in the database and editable at
  runtime; prompt caching covers the career-base context. See [`docs/05-agents.md`](docs/05-agents.md).
- **Documents** — WeasyPrint for PDF with three templates (`executive_bold`, `plex_ledger`,
  `slate_accent`); DOCX via pandoc
- **Email** — Resend (magic-link auth and notifications)
- **Hosting** — Render (Frankfurt) and Cloudflare Pages + R2

## License

Proprietary. Copyright © 2026 Carmelo Abramo. All rights reserved.

No part of this software may be used, copied, modified, merged, published, distributed,
sublicensed, or sold without explicit written permission from the copyright holder. See
[`LICENSE`](LICENSE).
