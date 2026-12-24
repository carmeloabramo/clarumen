# Environment Variables

> **Historical context.** Until January 2027 Clarumen also ran as a hosted
> service on Render and Cloudflare Pages, with AWS SES for mail and AWS Bedrock,
> later OpenRouter EU, for the LLM. That setup is retired. Clarumen is now
> self-hosted only: see [32-self-hosting.md](32-self-hosting.md). Passages
> below that describe Render, Cloudflare, Bedrock, SES or a production service
> are kept as a record of how it ran, not as current instructions.

Two environments, two mechanisms. **Do not read this file as one list** — production and
local dev overlap only partially, and several variables that matter in one are meaningless
in the other.

| | Where values live | Source of truth |
|---|---|---|
| **Production** | Render env group **`clarumen-config`**, shared by `clarumen-api` / `-worker` / `-cron` | [`render.yaml`](../render.yaml) for the non-secrets; the Render dashboard for `sync: false` secrets |
| **Local dev** | `backend/.env` and `docker-compose.yml` | `.env.example` |

Defaults are declared in `backend/app/config.py` (`Settings`). Anything not set falls back
there — which is why the local/NAS path keeps working unchanged while production flips
behaviour purely through env.

---

## Production — the Render `clarumen-config` group

**Non-secrets are committed** in `render.yaml`, so they are reviewable in git and cannot
drift silently.

| Variable | Value | Why |
|---|---|---|
| `LLM_PROVIDER` | `openrouter` | OpenRouter's EU endpoint (needs `OPENROUTER_LLM_API_KEY`); live since 2026-12-07 (#200). `bedrock` is the rollback (AWS Bedrock EU). Default is `anthropic` (direct SDK) — that's the local/dev path. |
| `AWS_REGION` | `eu-central-1` | Bedrock region (rollback only since 2026-12-07). See `07-deployment.md` §LLM residency for why "eu-central-1" is shorthand for an EU **cross-region inference profile**. |
| `STORAGE_BACKEND` | `s3` | Selects `S3Storage`. Default `local` writes to the filesystem — correct for dev, wrong for Render's ephemeral disk. |
| `STORAGE_REGION` | `auto` | R2 requires `auto`; plain AWS S3 would use a real region. |
| `STORAGE_BUCKET` | `clarumen-artifacts` | Cloudflare R2, EU jurisdiction. |
| `RETENTION_IN_WORKER` | `false` | Moves the retention sweep out of the worker's in-process loop and into the `clarumen-cron` service. Default `true` keeps the NAS/compose behaviour. |
| `BASE_URL` | `https://clarumen.com` | Baked into magic-link hrefs. **Wrong value here silently breaks login** — the email arrives, the link goes nowhere. |
| `API_BASE_URL` | `https://api.clarumen.com` | The API's own public origin: the OAuth issuer and the `/mcp` resource in the well-known documents (`services/oauth.py`). Unset = taken from the request, which behind Render's proxy can come out as `http://`; MCP clients then fail discovery. |
| `COOKIE_DOMAIN` | `.clarumen.com` | Load-bearing for the `clarumen.com` ↔ `api.clarumen.com` split. Unset (the default) makes the cookie host-only and cross-origin auth fails. |
| `CORS_ORIGINS` | `https://clarumen.com` | Comma-separated. Read in `main.py`, not `Settings`. Must be an explicit origin — `*` is invalid with credentials. |
| `TRUST_CF_CONNECTING_IP` | `true` | Safe **only** because Render fronts the service with its own Cloudflare, which overwrites the header. See `07-deployment.md`. |
| `MAIL_FROM` | `Clarumen <noreply@clarumen.com>` | Must match an SES-verified identity or sending fails. |
| `SES_CONFIGURATION_SET` | *(unset)* | Optional. Attaching a set with **archiving** enabled would store message bodies at rest and undo the reason for the move. |

### Secrets (`sync: false` — never committed)

Blueprint `sync: false` keys are **never auto-created** — they don't even appear as blank
rows. A missing one fails the deploy at `Settings()` validation, which is how the first
Render deploy failed.

| Variable | Notes |
|---|---|
| `SESSION_SECRET` | `openssl rand -hex 32`. **Boot fails without it.** Rotating logs everyone out. |
| `DATA_ENCRYPTION_KEY` | `openssl rand -hex 32`. **Boot fails without it** — though `services/crypto.py` still has zero callers, so nothing is encrypted with it yet. |
| `STORAGE_ENDPOINT_URL` | R2 S3 endpoint, `https://<account>.eu.r2.cloudflarestorage.com`. |
| `STORAGE_ACCESS_KEY` / `STORAGE_SECRET_KEY` | R2 API token scoped to the bucket. |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | IAM user `clarumen-bedrock` (invoke + discovery). Rollback only since 2026-12-07; remove with the Bedrock decommission. Bedrock also resolves via the boto3 default chain. |
| `SES_ACCESS_KEY_ID` / `SES_SECRET_ACCESS_KEY` | IAM user `clarumen-ses-send`: `ses:SendEmail` only, conditioned on `ses:FromAddress = noreply@clarumen.com`. Deliberately **not** the Bedrock `AWS_*` pair — a leaked mail key cannot spend the LLM budget, and a leaked Bedrock key cannot send mail. |
| `SENTRY_DSN` | EU project (`ingest.de.sentry.io`), **set 2026-08-22**. Lives in `clarumen-config`, so all three services read it — API, worker and cron each call `init_sentry()` from `app/observability.py`. |
| `OPENROUTER_API_KEY` | Admin → Model lab only (`services/model_lab.py`). Scoped to `clarumen-api`. Key from the OpenRouter `clarumen-lab` workspace (EU only, Safety Retention allowed), so invented test data only, never user data. The lab calls `OPENROUTER_BASE_URL` (default and only accepted host: `https://eu.openrouter.ai/api/v1`). Unset = the lab is off. |
| `OPENROUTER_LLM_API_KEY` | Production LLM key, read only when `LLM_PROVIDER=openrouter`. Shared group (api, worker, cron). Key from the OpenRouter `Clarumen` workspace (guardrail `clarumen-eu-zdr`: EU only, ZDR only, no training). Never the lab key. |
| `PAYMENTS_ENABLED` | Default `false` (unset on Render). While false, `POST /billing/checkout` answers 503 before reaching Stripe, whatever keys are set; portal + webhook stay up. Flip together with `SHOW_PRICES` at paid launch — `docs/26-stripe-go-live.md`. |
| `COACH_WRAPUP_COMBINED` | Default `true`. At coach session close, one Haiku call returns memory operations and the closing commitment (`coach_session_wrapup`, migration 0229). `false` goes back to two separate calls without a code change. |
| `STRIPE_SECRET_KEY` | Sandbox key set 2026-08-23. **Scoped to `clarumen-api` ONLY**, not `clarumen-config` — the worker and cron have no business holding a key that can issue refunds. Same reasoning as the `BACKUP_*` keys on `clarumen-cron`. |
| `STRIPE_WEBHOOK_SECRET` | Signs every webhook; it is the **only** thing authenticating that public route. Per-endpoint AND per-mode — a sandbox `whsec_` will not verify live traffic. Unset → the webhook 503s, which is correct: an unverifiable webhook is an unauthenticated public write endpoint. |
| `STRIPE_PRICE_PRO_MONTHLY` | Price id, not an amount. [amount]/month, `tax_behavior: inclusive`. |
| `STRIPE_PRICE_PRO_QUARTERLY` | [amount] for one 3-month phase, then the schedule rolls to the monthly price. Not a renewing quarterly plan — see the Wet van Dam ADR in `docs/13-decisions.md`. |

All four are optional: unset, checkout returns 503 and the webhook fails closed, rather than the
service failing to boot.

> ⚠ **Managed Payments is NOT an environment variable — do not go looking for one.** Stripe acts
> as merchant of record (and remits EU VAT) only when three things line up, none of them in this
> file:
>
> 1. `managed_payments={"enabled": True}` on the Checkout Session — in
>    `services/billing.py::create_checkout_session`, not config.
> 2. An eligible **product tax code** on the Stripe product (`txcd_10105001`, AIaaS - Cloud Based
>    - Personal Use).
> 3. The Dashboard toggle + Managed Payments terms of service, at
>    `dashboard.stripe.com/settings/managed-payments` — **per mode**, like `whsec_`. Enabling it
>    in the sandbox does nothing for live.
>
> Enabled in **sandbox** 2026-08-23 and confirmed on a paid invoice
> (`automatic_tax.liability: {type: "stripe"}`). **Live is still off**, and cannot be enabled
> until the account is activated (`details_submitted: false`). Cost is a 3.5% per-transaction
> surcharge. See the 2026-08-23 "availability is not adoption" ADR in `docs/13-decisions.md`.

### Injected by Render, not set by hand

| Variable | Source |
|---|---|
| `DB_URL`, `DB_DIRECT_URL` | `fromDatabase` on `clarumen-db`. A validator in `config.py` coerces Render's `postgres://` to `postgresql+psycopg://`. |

---

## Local development

`cp .env.example backend/.env`. Minimum to boot: `SESSION_SECRET`, `DATA_ENCRYPTION_KEY`,
`DB_URL`. Add `ANTHROPIC_API_KEY` for LLM features. Mail is optional locally: with no SES
credentials the magic link is logged instead of sent, which is usually what you want.

| Variable | Default | Notes |
|---|---|---|
| `DB_URL` | — | Required. `postgresql+psycopg://user:pass@db:5432/clarumen`. |
| `POSTGRES_USER` / `_PASSWORD` / `_DB` | — | Consumed by the `db` container in `docker-compose.yml`; must agree with `DB_URL`. Not read by the app. |
| `BASE_URL` | `http://localhost:8080` | |
| `ANTHROPIC_API_KEY` | — | Only used when `LLM_PROVIDER=anthropic` (the default). Read via `os.environ`, not `Settings`. |
| `STORAGE_BACKEND` | `local` | |
| `STORAGE_LOCAL_ROOT` | `/data/pdfs` | Filesystem root for `LocalStorage`. **This is the last surviving trace of the old `PDF_DIR`** — the DB columns hold storage *keys* now, not paths. |
| `LLM_MODEL` | `claude-sonnet-5-5` (since `0272`; was `claude-opus-4-8`) | Overrides the default model. **Not set in production.** |
| `LLM_BEDROCK_MODEL_MAP` | — | JSON, merged over the built-in Bedrock map. Only matters on rollback. |
| `OPENROUTER_LLM_BASE_URL` | `https://eu.openrouter.ai/api` | The SDK appends `/v1/messages`. Any host other than `eu.openrouter.ai` is refused (`LLMError`, ERROR log). |
| `LLM_OPENROUTER_MODEL_MAP` | — | JSON, merged over the built-in logical-name → slug map (Haiku 5.5, Sonnet 5.5, Opus 5.5, plus the 4.x names). Non-slug values are ignored with an ERROR log. |
| `LOG_LEVEL` / `LOG_FORMAT` | — | structlog output. |
| `FOUNDER_EMAIL` | `owner@example.com` (in `render.yaml`) | Destination for **operational** notifications: inbound segment leads *and* spend-anomaly pages. Unset ⇒ both senders no-op with a log warning; the DB row is still written, so **the failure is silent**. `/admin/health` reports `spend_paging_configured` for exactly this reason. Was absent from `render.yaml` until 2026-08-22 while the code already depended on it. |
| `OPS_DIGEST_ENABLED` | `true` (default) | Nightly ops digest email to `FOUNDER_EMAIL` at the end of the cron run (`services/ops_digest.py`). No LLM cost. `false` stops it. Read by `clarumen-cron` only. |
| `WORKER_HEARTBEAT_PATH` | — | Worker liveness file. |
| `BACKUP_BUCKET` | `clarumen-backups` | Off-platform backup target (R2, EU). Set in `render.yaml`. |
| `BACKUP_ENDPOINT_URL` | — | R2 S3 endpoint — **same value as `STORAGE_ENDPOINT_URL`** (per account + jurisdiction, not per bucket). ⚠ Endpoint only, **no bucket path**: boto3 takes the bucket separately, and appending it doubles the path. |
| `BACKUP_ACCESS_KEY` / `BACKUP_SECRET_KEY` | — | R2 token scoped to `clarumen-backups` **only**. Deliberately NOT the `STORAGE_*` pair. |
| `BACKUP_ENCRYPTION_KEY` | — | Passphrase for the at-rest AES-256-CBC encryption of the dump. **Escrow it outside Render before setting it** — a key that exists only inside the system being backed up is worthless in the disaster it exists for. |

> **The five `BACKUP_*` keys live on the `clarumen-cron` service ONLY** — never in the shared
> `clarumen-config` group that the API and worker also mount. R2 has no write-only permission
> (the narrowest grant, `Object Read & Write`, includes delete), so a backup the app's own
> credentials could reach would be a backup the app could erase. Unset ⇒ the nightly backup
> no-ops with a warning and `/admin/health` reports the last successful run as "Never".
> Design: `docs/20-backup-and-restore.md`.
| `VITE_API_BASE` | `/api` | **Frontend, build-time.** Production Pages builds set `https://api.clarumen.com/api`. Baked into the bundle — changing it needs a *rebuild*, not a redeploy. |
| `VITE_SITE_PASSWORD` | — | Legacy `PasswordGate`, unwired 2026-06-18. Not set anywhere since 2026-12-07: the only build that passed it (`build-images.yml`, NAS images) was removed; delete the GitHub secret too. Re-enabling would mean setting it in the Cloudflare Pages build env — and it is visible in the bundle, so it is never an access control. |

Tuning knobs with sane defaults (`config.py`): `DB_TRANSACTION_POOLER`, `DB_POOL_SIZE`,
`DB_MAX_OVERFLOW`, `ASSESSMENT_*` (concurrency, lease, poll), `URL_EXTRACT_*` (enabled,
deny-domains, max bytes, user agent).

---

## Security notes

- **Never commit `.env`.** Gitignored by default.
- `APP_SECRET` was removed 2026-06-10: the on-disk value had leaked into committed compose
  files and was rotated away. Its two jobs are now `SESSION_SECRET` and
  `DATA_ENCRYPTION_KEY`, both required, both `openssl rand -hex 32`. A leftover
  `APP_SECRET` is ignored.
- **Production secrets live only in the Render dashboard** and the owner's password
  manager. They were generated fresh for the cloud — **not** reused from the NAS.
- Rotation cadence is **not yet documented** — it belongs in the E2 runbooks
  (`cloud-migration-status.md`). Rotating `SESSION_SECRET` is a planned full re-auth event.

## Resend configuration

The credentials alone are not enough — one setting is load-bearing for magic-link security.

- **Click-tracking must stay OFF.** With it on, the provider rewrites links in the email
  body, so the magic-link token passes through their logs before reaching the user — a
  credential in a log, and a scanner following the wrapper burns the single-use token.
  On SES, tracking lives on a **configuration set**, and this code attaches none: keep
  `SES_CONFIGURATION_SET` unset, or pointed only at a set with tracking *and* archiving
  disabled. (The same requirement applied to Resend, where it was a dashboard toggle,
  off by default.)
- The sending domain must match `MAIL_FROM`. `clarumen.com` is verified in SES
  `eu-central-1` with Easy DKIM, MAIL FROM `mail.clarumen.com` — see `07-deployment.md`
  for the DNS records.

## Self-hosting

A self-hosted install (`docs/32-self-hosting.md`) reads `.env` through Docker Compose; the
annotated template is `.env.example`. Variables added for it on 2026-12-16 (migration `0297`):

| Variable | Default | Meaning |
|---|---|---|
| `PASSWORD_LOGIN_ENABLED` | `false` | Password sign-in for existing accounts (`python -m app.cli create-admin` / `set-password`) |
| `MAGIC_LINK_ENABLED` | `true` | `false` refuses `/auth/request` and hides the magic-link form |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | empty | Both set = "Sign in with Google" for existing accounts. Redirect URI `<BASE_URL>/api/auth/google/callback` |
| `POSTGRES_PASSWORD` | required | Compose builds `DB_URL` from it |
| `DATA_ROOT` | `./data` | Host directory for Postgres data and generated files |
| `CLOUDFLARE_TUNNEL_TOKEN` | empty | Only for `--profile connector` |

The defaults leave the hosted setup unchanged.
