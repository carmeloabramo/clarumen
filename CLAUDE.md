# Clarumen — project conventions for Claude Code

Single source of truth for working in this repo. Picked up automatically by every Claude Code session. Project-level — overrides nothing in `~/.claude/CLAUDE.md`, just adds context for this codebase.

## Stack

| Layer | Tech |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic, Postgres 16 |
| Frontend | React 18, Vite 6, TypeScript 5.7 strict, Tailwind 3.4, shadcn/ui, next-themes (light/dark/system), sonner, Radix primitives, lucide-react, TipTap, `@uiw/react-md-editor`, `@dnd-kit` |
| LLM | Anthropic Claude, either **direct** (`LLM_PROVIDER=anthropic`, key `ANTHROPIC_API_KEY`; the self-hosted default) or **via OpenRouter's EU endpoint** (`LLM_PROVIDER=openrouter`, base URL `https://eu.openrouter.ai/api`, enforced in code; key `OPENROUTER_LLM_API_KEY`). Logical names map to OpenRouter slugs at call time in `agents/__init__.py`. **Every prompt is pinned** (migration `0272`): **Haiku 5.5** for 14 small-class kinds, **Sonnet 5.5** for the other 17 (incl. `enrich_clean`, `coach_extractor`); **no prompt runs on Opus**. `_default_model()` returns `claude-sonnet-5-5`. AWS Bedrock was removed in the 2026-12-23 self-hosting cleanup. Choice and evidence: `docs/13-decisions.md` (2026-12-06/07). |
| Email | Optional. Password sign-in needs no email provider; when the `SES_*` / AWS keys are unset the mailer logs magic links instead of sending. See `backend/app/services/mailer.py` |
| Hosting | **Self-hosted only.** Docker Compose (`docker-compose.yml`): api, worker, cron, web (nginx), Postgres, a nightly `pg_dump` backup service and an optional cloudflared tunnel for the MCP connector. Guide: `docs/32-self-hosting.md`. |
| Deploys | Push to `main` → GitHub Actions (`build-images.yml`) publishes `ghcr.io/carmeloabramo/clarumen-api` and `-web` (`latest` and `sha-…`). **Nothing auto-deploys anywhere**; `main` no longer ships to a hosted service. |
| Releases | `release.yml` (release-please) keeps one `chore(main): release X.Y.Z` pull request open, built from the commits merged since the last release. Merging it tags the version, writes the GitHub release and publishes the `X.Y.Z` images. Installs pick it up with `scripts/selfhost/update.sh`. Don't tag, edit version numbers or edit `CHANGELOG.md` by hand. Why: `docs/13-decisions.md` (2026-12-30). |
| Hosting (historical) | Render + Cloudflare Pages/R2 + AWS SES, 2026-08-20 to January 2027 (auto-deploy frozen 2026-12-24, then retired). `docs/07-deployment.md` is the record. |

## Where to find things

| Topic | File |
|---|---|
| High-level architecture | `docs/01-architecture.md` |
| Data model + migrations | `docs/02-data-model.md` (current head documented there) |
| Backend conventions | `docs/03-backend.md` |
| Frontend conventions | `docs/04-frontend.md` |
| LLM agents | `docs/05-agents.md` |
| Auth model | `docs/06-auth.md` |
| Self-hosting (install, backups, updates) | `docs/32-self-hosting.md` |
| Deployment (hosted era, historical) | `docs/07-deployment.md` |
| Environment variables | `docs/08-environment.md` |
| Roadmap (canonical) | `docs/09-roadmap.md` |
| Coding conventions | `docs/10-conventions.md` |
| Decision log (ADRs) | `docs/13-decisions.md` |

When you need to know "why is X like this?" — check `docs/13-decisions.md` first.

## Specialised subagents

Defined in `.claude/agents/`. Use `Agent` tool with `subagent_type` to invoke. Their tool permissions are intentionally tight — they can't drift outside their lane.

| Subagent | Use when |
|---|---|
| `db-engineer` | Migration design, schema/index decisions, query review. **Read-only** on the codebase. |
| `frontend-dev` | Pages, components, theme issues, shadcn primitive work. Can edit `frontend/`. |
| `prompt-engineer` | Auditing or rewriting LLM agent prompts. Knows ICF/OARS/GROW/STAR/ATS/MI. Edits only `backend/app/agents/`. |
| `security-auditor` | Pre-launch reviews, GDPR/OWASP passes, secret/threat review. **Read-only**. |
| `code-reviewer` | Diff-based review against project conventions. Invoked by `/postmortem`. |

Resist the urge to spawn a general-purpose Agent for tasks one of the specialists owns — the specialist gives sharper output and respects project conventions automatically.

## Slash commands

| Command | What it does |
|---|---|
| `/postmortem` | Runs `code-reviewer` against `git diff HEAD~1` and captures lessons in `docs/13-decisions.md`. Run after every meaningful ship. |
| `/decision <one-liner>` | Appends a new ADR-style entry to `docs/13-decisions.md`. |
| `/ship-check` | Pre-push checklist: `npm run build`, summarise `git status` + outgoing commits, remind on roadmap updates. |

## Conventions

### Commits

Conventional commits: `feat(scope): …`, `fix(scope): …`, `docs(scope): …`, `chore(scope): …`, `refactor(scope): …`. Scope is the file/area touched (e.g. `feat(coach):`, `docs(roadmap):`). Small focused commits over large ones.

**The type sets the next version**, and a squash merge can use the pull request title, so give both the right type: `fix` → patch, `feat` → minor, `feat!` or a `BREAKING CHANGE:` footer → major (an existing install needs a manual step, or loses something). `docs`, `chore`, `refactor`, `test` and `ci` alone release nothing. A title with no type is left out of the version and the changelog.

### Migrations

Files in `backend/alembic/versions/NNNN_short_name.py`, four-digit zero-padded prefix. Every migration writes a `downgrade()`. **Forward-only in production** — but the `downgrade()` is required for local development. Current head: see `docs/02-data-model.md` — single source of truth; this file stopped pinning the number after it drifted five migrations behind (Batch 6). (Note: 0033 is destructive and has no meaningful downgrade — Phase 1.8 tenancy collapse.)

### Frontend

- Primitives come from `@/components/ui/*` — install new ones with `npx shadcn@latest add <name>` (config in `components.json`).
- Brand colour is `text-primary` / `bg-primary` / `--primary` (mapped to sage in CSS variables) — **not** `bg-brand-700`. Brand palette `brand-*` exists in Tailwind config for one-off accents, not for primary actions.
- Loading states use `<Skeleton>` from `@/components/ui/skeleton`. Don't write the string `"Loading…"`.
- Toasts via `sonner`: `import { toast } from 'sonner'`, `toast.success('…')`. Mounted once in `Layout.tsx`. The old `components/Toast.tsx` was deleted — don't reintroduce it.
- Theme: `next-themes` with `attribute="class"`. Use `const { resolvedTheme } = useTheme()` to read.
- Path alias: `@/*` → `src/*`. Set up in `vite.config.ts` + `tsconfig.json`.

### Backend agent calls

- All LLM calls route through `backend/app/agents/__init__.py::call()` for budget accounting + usage logging.
- Four exceptions bypass `call()` — each for a documented reason:
  - `backend/app/agents/safety.py` (distress detection, Haiku 5.5) — cheap synchronous safety check; routing through `call()` would couple safety to budget gating, which would be wrong.
  - `backend/app/agents/topic_classifier.py` (off-topic guard, Haiku 5.5) — same rationale as safety; cheap, synchronous, must never block on budget.
  - `backend/app/agents/coach_extractor.py` (Sonnet 5.5 pinned) — can run from a background trigger where account-level budget gating would be wrong.
  - `backend/app/agents/role_summary_restructurer.py` (Haiku 5.5 pinned) — small synchronous Haiku reshape; called from migration 0040 backfill where no account/budget context exists.
  - All four still read their prompt body from `prompt_templates` since migration 0074 (Phase 1.6.e #3). The three that don't take `db` (safety / topic_classifier / role_summary_restructurer) accept it as an optional kwarg with a `_BOOTSTRAP_SYSTEM` fallback for eval-test + migration-backfill paths.
- The shared `_strategy_context(db, profile_id)` helper assembles per-profile context (Career Base, master CVs, achievements, positioning, personality results) and is cached at the Anthropic prompt-cache layer. Every agent that needs context passes it as the second system block with `cache_control: {"type": "ephemeral"}`.
- All agent prompts live in the `prompt_templates` table (DB), editable via `/admin/prompts` — including the coach prompt (DB-stored since migration `0019`; `coach_system` v11 as of `0172`).
- `backend/app/services/seed.py:DEFAULT_PROMPTS` is bootstrap-only — read once by migration `0011_platform_model.py` via `INSERT … ON CONFLICT DO NOTHING` on first creation of the database. The inline `*_PROMPT_V*` constants there are frozen at first-seed content per kind. Current canonical prompt content lives in the latest migration that touches each `kind` (Phase 1.6.d audits in `0068`-`0071`, Phase 1.6.e audits in `0072`-`0073`; `cover_letter` v3 in `0177`; earlier hardening in `0046` / `0048` / `0049` / `0055` / `0063`). Do not edit the inline constants when bumping a prompt — see the `2026-05-20` ADR in `docs/13-decisions.md` for the rationale.

### Cost / model routing

- **Haiku 4.5**: classification (safety, topic guard), distress detection, doc-only diffs, commit-message drafting.
- **Sonnet 4.6**: most code work, refactors, test writing.
- **Opus 4.7**: architecture review, security review, agent prompt rewrites, anything where reasoning depth pays back the cost.

Tell me when to switch with `/model` — but as a default, follow this routing. Don't quietly use Opus for a doc shuffle.

### Prompt cache discipline (long sessions)

- Stable content (this file, plan files, `docs/` tree, agent definitions) high in the prompt — gets cached.
- Volatile content (file diffs, big command output, search results) low in the prompt.
- Drop big intermediate results explicitly when done. Don't keep 500-line outputs in context "just in case."
- On long autonomous sessions: target ~80% cost savings via the prompt cache — keep stable blocks in the same order across turns.

### Workflow defaults

- **Multi-file reads run in parallel.** Single message, multiple tool calls. Always.
- **Edit > Write** for known files. Use `Write` only for new files or full rewrites.
- **Glob/Grep for discovery**, not `Bash` with `find` or `grep`.
- **Plan mode for anything bigger than a single-file edit.** The plan file at `~/.claude/plans/` carries the design forward.
- **Markdown decisions go in `docs/13-decisions.md`**, not in the conversation. Use `/decision` to capture them in the moment.

## What I never do without asking

- `git push --force` (especially to `main`)
- `git reset --hard`, `git checkout .`, `git restore .`
- Drop or downgrade Alembic migrations in production
- Modify `.github/workflows/`
- Modify this file (`CLAUDE.md`)
- Modify subagent definitions in `.claude/agents/`
- Skip git hooks (`--no-verify`)
- Run anything that touches the NAS, Render or Cloudflare without explicit confirmation

## Deferred but worth knowing about

- **Hosted service — retired.** Clarumen ran on Render + Cloudflare from 2026-08-20; the code for it (render.yaml, Bedrock, the EU withdrawal function) was removed in the 2026-12-23 self-hosting cleanup and the remaining services are shut down in January 2027. Anything in `docs/` that describes Render, Cloudflare, Bedrock or SES is a record, not an instruction.
- **Anthropic Agent SDK background jobs**: weekly LLM cost report, nightly prompt audit, on-PR review bot. Not implemented.
- **i18n (EN+IT+ES+FR)**: implemented — app UI and marketing site are translated in all four languages, auto-served by browser locale (`i18next-browser-languagedetector`, in `frontend/src/i18n/index.ts`) and pinned to `account.interface_language` after login. UI language stays separate from CV language (LLM translates at tailoring time). Still deferred: SEO localization (per-language URLs, `hreflang`, dynamic `<html lang>`/meta), a public language switcher, and a native-review QA pass of the machine-translated IT/ES/FR copy — see the 2026-06-17 i18n ADR in `docs/13-decisions.md`.
- **Customer support tooling**: deferred decision (Plain.com / HelpScout / Crisp) — triggered at ~50 users.
