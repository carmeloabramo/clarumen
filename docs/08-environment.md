# Environment Variables

All variables are set in `.env` (local dev) or in the docker-compose env block (production). Copy `.env.example` to get started.

## Required

| Variable | Example | Description |
|----------|---------|-------------|
| `SESSION_SECRET` | `openssl rand -hex 32` | Bucket A A3 — signs the `ja_session` cookie. **Required** (boot fails without it). Rotating forces all logged-in users to re-authenticate. |
| `DATA_ENCRYPTION_KEY` | `openssl rand -hex 32` | Bucket A A3 — derives the AES-GCM key for `app/services/crypto.py`. **Required** (boot fails without it), though no data is encrypted with it yet. |
| `DB_URL` | `postgresql+psycopg://user:pass@db:5432/clarumen` | SQLAlchemy connection string for Postgres. |
| `RESEND_API_KEY` | `re_abc123…` | Resend API key for sending magic-link emails. Get one at resend.com. |
| `BASE_URL` | `https://jobs.yourdomain.com` | Public base URL. Used to construct magic-link hrefs in emails. Must be accessible from the user's browser. |

## Postgres (used by `db` container)

| Variable | Example | Description |
|----------|---------|-------------|
| `POSTGRES_USER` | `clarumen` | Postgres superuser name. Must match `DB_URL`. |
| `POSTGRES_PASSWORD` | `changeme` | Postgres password. Must match `DB_URL`. |
| `POSTGRES_DB` | `clarumen` | Database name. Must match `DB_URL`. |
| `POSTGRES_HOST` | `db` | Hostname. `db` inside Docker network. |
| `POSTGRES_PORT` | `5432` | Default Postgres port. |

## Optional

| Variable | Default | Description |
|----------|---------|-------------|
| `WEB_PORT` | `8080` | Host port the `web` container binds to. Change if 8080 is taken. |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:8080` | Comma-separated list of allowed CORS origins. Add your production domain. |
| `COOKIE_DOMAIN` | _(unset, host-only)_ | `Domain` attribute on the `ja_session` cookie. Leave unset for the single-host NAS deploy and local dev. Set to `.clarumen.io` at the Vercel/Fly cutover so the apex frontend and the `api.` subdomain share the session — the split fails auth without it (improvement-report P2). |
| `FOUNDER_EMAIL` | _(unset)_ | Where lead notifications from the `/for-coaches` + `/for-companies` "request access" forms and the `/contact` form are emailed. Best-effort: when unset, the lead is still written to `access_requests` (and shown at `/admin/leads`), only the email is skipped (mailer logs a warning). |
| `SENTRY_DSN` | _(unset)_ | If set and `sentry-sdk[fastapi]` is installed, enables Sentry error tracking. |
| `LOG_FORMAT` | _(unset, pretty)_ | Set to `json` in production. Switches `structlog` from human-readable ConsoleRenderer to JSON output (Loki / Grafana ready). |
| `LOG_LEVEL` | `INFO` | Standard Python logging level. Set to `DEBUG` for verbose tracing. |
| `DATA_ROOT` | _(unset)_ | Used by `deploy/truenas/docker-compose.nas.yml` only. Path prefix for NAS dataset mounts (e.g. `/mnt/tank/apps/clarumen`). |
| `BACKUP_RCLONE_REMOTE` | _(unset)_ | Optional. rclone remote name for off-NAS backup uploads (e.g. `b2-eu:clarumen-backups`). See `docs/07-deployment.md` Backups → Off-NAS copy. |
| `BACKUP_RCLONE_PATH` | _(unset)_ | Optional. Path prefix inside the remote bucket (e.g. `clarumen-prod`). |

### Deprecated — daily LLM budget caps (bootstrap-only)

`LLM_ACCOUNT_DAILY_BUDGET_CENTS` (legacy alias `LLM_PROFILE_DAILY_BUDGET_CENTS`) and `LLM_DAILY_BUDGET_CENTS` previously set the per-account and global daily LLM spend caps. As of the 2026-05-29 ADR the caps live in the `platform_config` DB row and are managed in **`/admin/settings`**. Migration `0115` reads these env vars **once** to seed the DB on upgrade; after that they are **ignored at runtime**. Set the caps in the admin UI, not here. The vars can stay in `docker-compose.nas.yml` harmlessly, but removing them avoids confusion.

## Frontend build-time variables (GitHub Actions secrets)

These are passed as Docker build args during CI and baked into the compiled JS bundle. They are **not** runtime env vars — setting them in docker-compose has no effect.

| Secret name | Default | Description |
|-------------|---------|-------------|
| `VITE_SITE_PASSWORD` | _(retained; gate unwired)_ | Was the pre-launch password screen. **No longer active** — `<PasswordGate>` was removed from `App.tsx` on 2026-06-18 (invite codes gate signup now), so this secret is ignored even when set. Kept as a fast kill-switch: re-wrap `<BrowserRouter>` in `<PasswordGate>` to use it again. |

To add or update: **GitHub repo → Settings → Secrets and variables → Actions → New repository secret**. A push to `main` triggers a rebuild with the new value baked in.

## Security notes

- Never commit `.env` to git. It is gitignored by default.
- `APP_SECRET` was removed on 2026-06-10 (improvement report P0-3/P1-2): the on-disk value had leaked into committed compose files and was rotated away entirely. Its two jobs are now `SESSION_SECRET` (cookie signing) and `DATA_ENCRYPTION_KEY` (data key) — both required, both `openssl rand -hex 32`. A leftover `APP_SECRET` in an env file is ignored.
- `RESEND_API_KEY` is sensitive — rotate it if exposed. Keep it out of docker-compose YAML files that are committed to git; pass it via a secret manager or `.env` file on the host.
- `POSTGRES_PASSWORD` should be a strong random string in production. The default in `.env.example` is intentionally weak — change it.

## Resend configuration

The Resend API key alone is not enough; two dashboard settings must be set correctly for the magic-link flow to be secure.

- **Click-tracking — DISABLED for the magic-link template** (Bucket A A6). Resend rewrites links inside templates with click-tracking enabled, which logs the rewritten URL (including the `?token=` query parameter) before forwarding the user. With click-tracking on, the magic-link token is recorded in Resend's logs before it reaches the user, which is both a credential-in-logs risk and burns the single-use token if the user clicks the wrapper twice. Toggle off at **Resend dashboard → Domains → (the domain) → Click tracking**, or per-template if the dashboard supports it.
- **Open-tracking** is acceptable (no token leakage; just a transparent-pixel beacon) but disable if you want to minimise telemetry on transactional email.
