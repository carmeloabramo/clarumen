# Job Applier

A self-hosted job-hunting workbench. Paste a job ad, get a brutal-honest fit assessment grounded in your own master CVs and achievement library, generate a tailored ATS-friendly CV PDF, and track every opportunity through a kanban funnel.

Built to run on TrueNAS Scale 24.10 (or any Docker host). Single-user / family scale. Multi-profile, no passwords. LLM calls go through your own Anthropic API key.

## What it does

- **Capture** — paste a job ad URL + raw text. The LLM extracts title, company, requirements, comp, etc. into a structured record.
- **Assess** — grades the role 1-10 against your master CVs, achievement library, and positioning doc. Two views:
  - *Match view* — per-requirement evidence, with quotes from your CV/achievements and ready-to-use interview talking points.
  - *Gap view* — per-requirement misses with severity (blocker / soft / nice-to-have) and mitigation suggestions.
- **Tailor** — generates a markdown CV optimized for the role, renders to a clean ATS-friendly PDF in one of two templates (Classic Executive or Modern Minimalist).
- **Interview prep** — likely recruiter and hiring-manager questions, concerns and mitigations, suggested stories drawn from your achievement library.
- **Track** — kanban board: To Assess → Applied → Interview → Offer, plus Rejected. Notes and energy rating per card.

## Who this is for

People who:

- run a home server (TrueNAS Scale, Synology with Docker, a Linux VPS, Unraid, etc.)
- are actively job-hunting and want to cut per-application time without sending the same generic CV everywhere
- have an Anthropic API key (or are willing to get one — typical cost is single-digit dollars per month for active hunting)
- understand that "self-hosted" means the security model is "behind your VPN or reverse-proxy with auth" — there is no built-in login

If you want a hosted SaaS, this is not it.

## Status

Alpha. All planned v1 features (M0-M6) are implemented and the code is internally consistent, but the LLM and PDF pipelines have not been smoke-tested end-to-end by the author yet. Expect rough edges; file issues. Not recommended for production use beyond a personal job hunt.

## Requirements

- Docker host (Linux, ideally — WeasyPrint needs Cairo and Pango). TrueNAS Scale 24.10 is the primary target.
- ~500 MB RAM, negligible CPU.
- An Anthropic API key per profile. Sign up at https://console.anthropic.com.

## Install

### TrueNAS Scale 24.10

See [`INSTALL_TRUENAS.md`](INSTALL_TRUENAS.md) for the full guide. Short version:

1. Create datasets: `tank/apps/job-applier/postgres` and `tank/apps/job-applier/pdfs` (single pool also fine).
2. Set permissions in the UI (Owner: apps, mode 700 for postgres / 755 for pdfs).
3. Apps → Custom App → Install via YAML → paste `truenas-app.yaml`, edit placeholders, map volumes via the UI, set `WEB_PORT` if you want a non-default port, install. Images are pulled from GHCR — no SSH build step.
4. LAN access works out of the box. For external access, put your own reverse proxy with auth in front.

### Generic Docker host

```bash
git clone https://github.com/wealthyparrot/job-applier.git
cd job-applier
cp .env.example .env
# edit .env: set APP_SECRET (`openssl rand -hex 32`) and POSTGRES_PASSWORD
docker compose up --build -d
```

Open http://localhost:8080.

## First-run flow

1. **Create profile** — name, avatar emoji, paste your Anthropic API key (encrypted at rest with AES-GCM).
2. *(Optional)* paste your current CV — the wizard splits it into three master variants (transformation, systems & operations, technical product/platform). ~30 seconds.
3. Edit your **Strategy library**: master CVs, achievements (situation/action/impact/bullets), positioning doc, prompt templates.
4. **Board** → **+ Add job** → paste an ad. ~10s for normalization.
5. Click the card → **Assess** (~30s) → review match/gap views, copy talking points.
6. **Tailor CV** → pick variant + template → **Render PDF** → preview and download.
7. **Interview prep** → generate.
8. Drag the card across the funnel as you progress.

## Security

The app has **no built-in user authentication**. The profile picker is convenience, not security — anyone reaching the URL can pick any profile.

**Do not expose to the public internet.** Two acceptable deployment shapes:

- Behind a reverse proxy with auth (Authelia, Authentik, oauth2-proxy, Cloudflare Access).
- On a private network only (VPN, LAN-only).

API keys are encrypted at rest with a key derived from `APP_SECRET`. Rotating `APP_SECRET` invalidates all stored keys — you'd re-enter them per profile after rotation.

Per-profile rate limit: 10 LLM calls/minute. Sane default to prevent runaway cost from bugs.

## Stack

- **Backend** — FastAPI (Python 3.12), SQLAlchemy 2.0, Alembic
- **Frontend** — React + Vite + TypeScript + Tailwind, `@dnd-kit` for kanban drag-drop, `@uiw/react-md-editor` for inline editing
- **Database** — Postgres 16
- **LLM** — Anthropic Claude Opus 4.7 with prompt caching for strategy assets and adaptive thinking budgets per task
- **PDF** — WeasyPrint with two ATS-friendly CSS templates
- **Deploy** — docker-compose, primary target TrueNAS Scale 24.10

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
  .github/workflows/build-images.yml   CI: build + push api/web to GHCR
  docker-compose.yml
  docker-compose.truenas.yml
  truenas-app.yaml          ready-to-paste Custom App YAML
  INSTALL_TRUENAS.md        step-by-step TrueNAS install
```

## Backups

Use TrueNAS-native facilities: periodic ZFS snapshots on the `postgres` and `pdfs` datasets, plus an Rsync Task or Replication Task to push them off-box. Snapshots are crash-consistent so they're safe to take while Postgres is running. See `INSTALL_TRUENAS.md` §10.

## Roadmap

Likely v1.x candidates:

- Token cost tracking per profile
- Biweekly review dashboard (response rate, conversion by tier, energy histogram)
- Browser extension or bookmarklet for one-click capture
- Optional Playwright-based scraping for non-LinkedIn sources
- DOCX export

## Contributing

Issues and PRs welcome, but be aware this is hobby-scale. No CLA, no roadmap commitments.

## License

MIT. See [`LICENSE`](LICENSE).
