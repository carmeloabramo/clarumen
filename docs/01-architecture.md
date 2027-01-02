# Architecture

Clarumen is a self-hosted web application. One Docker Compose file (`docker-compose.yml`)
runs the web front end, the API, a background worker, a daily maintenance job and Postgres.
The only outside service it needs is an LLM provider.

To install, secure, back up or update it, see [`32-self-hosting.md`](./32-self-hosting.md).
It used to run as a hosted service too; that layout is kept as a record
[at the end of this page](#record-the-former-hosted-setup).

## Topology

```
Browser
  │  http(s)://<your address>   (your reverse proxy adds HTTPS)
  ▼
┌────────────────────────────────────────────────────────────┐
│ web       nginx :80: serves the React app, proxies /api    │
└──────┬─────────────────────────────────────────────────────┘
       ▼
┌────────────────────────────────────────────────────────────┐
│ api       FastAPI :8000: all routes, interactive LLM calls,│
│           PDF (WeasyPrint) and DOCX (pandoc)               │
├────────────────────────────────────────────────────────────┤
│ worker    python -m app.worker: job assessments from the   │
│           queue (FOR UPDATE SKIP LOCKED), lease reaper     │
├────────────────────────────────────────────────────────────┤
│ cron      python -m app.cron, daily at 03:00: retention,   │
│           coach memory, profile pass, optional backup      │
└──────┬──────────────────────────────────┬──────────────────┘
       ▼                                  ▼
  db: Postgres 16                    /data/files
  data, job queue, rate limits,      generated PDF and DOCX
  sessions, analytics events
```

- **One backend image.** `api`, `worker` and `cron` run the same image
  (`backend/Dockerfile`) with different commands.
- **Migrations run first.** A one-shot `migrate` container runs `alembic upgrade head`, and
  the other backend containers wait for it.
- **LLM calls go through one function.** `agents/__init__.py::call()` (plus four documented
  bypass agents) builds a Messages API request, and `LLM_PROVIDER` picks Anthropic directly or
  OpenRouter's EU endpoint. Each prompt kind is pinned to a model in `prompt_templates`.

## Key design decisions

- **API + worker, queue in Postgres** — FastAPI serves all API routes; interactive LLM calls (tailoring, coach, etc.) stay synchronous in the request (a human is waiting at a browser). Assessments are the exception since Stage 0 (2026-06-06): the API enqueues into the `assessment_queue` table (same transaction as the job write) and a dedicated worker container claims rows via `FOR UPDATE SKIP LOCKED` — durable across restarts, per-account fairness caps, no Redis or broker needed. See the 2026-06-06 Stage 0 ADR in `docs/13-decisions.md`.
- **No Redis, still** — the job queue lives in Postgres, and so does the shared rate limiter (`rate_limit_counters`, migration `0191`), which replaced per-process in-memory deques once web/worker/cron became separate processes. The session cookie is signed (itsdangerous) but now carries an opaque **session id** resolved against the `auth_sessions` table — so there *is* a server-side session store; it is simply Postgres.
- **PDF in-process** — WeasyPrint runs inside the API service; DOCX via pandoc. No separate render service. Output goes through `services/storage.py`: the local disk in a self-hosted install (`STORAGE_BACKEND=local`), or any S3-compatible bucket (`s3`).
- **Single-cookie auth** — one `ja_session` cookie carrying a signed session id. The app and the API share one origin, so the cookie is host-only. *(The original two-cookie account+profile model was collapsed in migration `0033`, Phase 1.8, when profiles were folded into accounts — ADR `decisions/0002` is marked superseded.)* See [`06-auth.md`](./06-auth.md).

See [`decisions/`](./decisions/README.md) for the full rationale behind each major choice.

## Request flows

### Authentication

With the settings in `.env.example`, you sign in with a password. Google sign-in is optional, and
magic links are off because they need an email provider.
All three end the same way: an `auth_sessions` row and the `ja_session` cookie.

#### Magic link

Note the two-hop verify: the emailed link points at the **SPA**, not the API, so
GET-only link scanners (Outlook Safe Links, Mimecast) never reach the backend and
cannot burn the single-use token.

```
Browser        Web (SPA)        API                   Mailer        DB
   │                │                  │                 │           │
   │ POST /api/auth/request {email}    │                 │           │
   │───────────────────────────────────►                 │           │
   │                │   rate-limit (10/hr IP, 3/hr email)│           │
   │                │   invite gate if invites_required  │           │
   │                │   find/create account ─────────────────────────►
   │                │   invalidate prior unused tokens ──────────────►
   │                │   store SHA-256(token), TTL 15 min ────────────►
   │                │   email link → {BASE_URL}/verify?token=…       │
   │                │                  │────────────────►│           │
   │ 200 {"ok":true}  (always — anti-enumeration)        │           │
   ◄───────────────────────────────────│                 │           │
   │                │                  │                 │           │
   │ click link → GET {BASE_URL}/verify?token=…                      │
   │───────────────►│  (static SPA route; API not touched)           │
   │                │                  │                 │           │
   │                │ POST /api/auth/verify {token}      │           │
   │                │─────────────────►│  (POST-only; GET ⇒ 405)     │
   │                │                  │ validate + mark used ───────►
   │                │                  │ INSERT auth_sessions ───────►
   │                │  200 {ok, account_id, is_new_account}          │
   │                │◄─────────────────│ Set-Cookie: ja_session      │
   │                │                  │ (signed session id)         │
   │  route: is_new_account ? /onboarding : /home                    │
   ◄────────────────│                  │                 │           │
```

### Job assessment (queue-based since Stage 0, 2026-06-06)

```
Browser → POST /api/jobs  (or /api/jobs/{id}/assess to re-run)
  api:
    1. Write/refresh the job row (assessment_status='pending')
    2. Enqueue into assessment_queue — SAME transaction as the job write
    3. Return immediately; frontend polls GET /api/jobs/{id} (4s)
       · poll response carries queue_position while pending

  worker (separate container, continuous loop):
    1. Claim a pending row: FOR UPDATE SKIP LOCKED, in-statement caps
       (account 2 / global 4), priority desc → FIFO; take a lease
    2. Load career base (3 master CVs + achievements + positioning
       + personality)
    3. Build the request (same shape for every provider):
         - system block (career base) → cached across calls for same profile
         - user block (job text + assessment prompt template)
    4. Call the model, validate JSON against Pydantic schema
       (429s: retry-after / full-jitter backoff, max 3)
    5. Persist assessment_json, fit_score, tier + finalize the queue
       row — one transaction
  (lease reaper re-queues rows from dead workers; terminal-fails at
   max attempts)
```

### CV PDF rendering

```
Browser → POST /api/jobs/{id}/render-pdf  {template_key}
  api:
    1. Load tailored_cv_md from job record
    2. Convert Markdown → HTML (markdown-it equivalent in Python)
    3. Apply template CSS (executive_bold [default], plex_ledger, or slate_accent)
    4. WeasyPrint: HTML+CSS → PDF bytes
    5. put_object() to storage under key {account_id}/{job_id}.pdf
       (local disk by default, S3-compatible optional — services/storage.py)
    6. Persist the KEY on the job row and return it
       · serving: GET /jobs/{id}/cv.pdf streams the bytes
         (with S3 storage: a 307 to a presigned URL)
         see api/artifacts.py::serve_artifact
```

## Networking

- `web` is the only container with a published port (`WEB_PORT`, default 8080). Put your
  reverse proxy in front of it for HTTPS.
- nginx serves the app and proxies `/api` to the API on the same origin.
- The optional Claude connector uses a second nginx port (8081) that serves only the MCP and
  OAuth endpoints. A Cloudflare Tunnel (`--profile connector`) can publish it without exposing
  the rest of the app.

`COOKIE_SECURE` is derived from the incoming request, so HTTPS gets `Secure` automatically.
See [`06-auth.md`](./06-auth.md).

## External dependencies at runtime

| Service | Used for | Required | Notes |
|---|---|---|---|
| **LLM provider** | All AI tasks | Yes | Anthropic directly (`LLM_PROVIDER=anthropic`, the default) or OpenRouter's EU endpoint (`openrouter`) |
| **Google sign-in** | Signing in to existing accounts | No | Off until `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set |
| **Cloudflare Tunnel** | Publishing the Claude connector | No | Only with `--profile connector` |
| **S3-compatible bucket** | Encrypted off-site database backup | No | The `BACKUP_*` settings |

## Record: the former hosted setup

> Clarumen also used to run as a hosted service on Render and Cloudflare. That service no longer
> exists. Everything below describes how it was built, in the words used at the time.

Clarumen is a managed-cloud web application. **Three Render services** (api, worker, cron)
plus **Cloudflare Pages** for the SPA, backed by managed Postgres, object storage and three
external APIs. Cloud mode is switched on purely by environment variables, which is what lets
the same image also run the local docker-compose stack.

Deployment specifics (what deploys what, DNS, rollback): [`07-deployment.md`](./07-deployment.md).

### Topology

```
┌──────────────────────────────────────────────────────────────┐
│  Browser                                                     │
└──────┬───────────────────────────────────┬───────────────────┘
       │ https://clarumen.com              │ https://api.clarumen.com
       │                                   │ (credentials: 'include')
┌──────▼─────────────────────┐   ┌─────────▼────────────────────┐
│  Cloudflare Pages          │   │  Render · clarumen-api       │
│  · React SPA (static)      │   │  FastAPI / uvicorn :8000     │
│  · SPA fallback: no        │   │  · Auth, jobs, strategy,     │
│    404.html ⇒ all paths    │   │    coach, career base        │
│    route to /              │   │  · LLM orchestration         │
│  · Built from frontend/    │   │  · WeasyPrint, in-process    │
│    on push to main         │   │  · preDeploy: alembic head   │
└────────────────────────────┘   └───┬──────────────┬───────────┘
                                     │              │
                    ┌────────────────▼───┐   ┌──────▼───────────────┐
                    │ Render Postgres 16 │   │ Cloudflare R2 (EU)   │
                    │ clarumen-db · fra  │   │ clarumen-artifacts   │
                    │ (also the job      │   │ key {account_id}/…   │
                    │  queue — no Redis) │   │ CV/letter PDF + DOCX │
                    └────────────────▲───┘   └──────────────────────┘
                                     │
┌────────────────────────────────────┴─────────────────────────┐
│  Render · clarumen-worker   (python -m app.worker)           │
│  · Claims assessment_queue rows (FOR UPDATE SKIP LOCKED)     │
│  · Runs assessments via the LLM; lease reaper; SIGTERM drain │
├──────────────────────────────────────────────────────────────┤
│  Render · clarumen-cron     (python -m app.cron, 03:00 UTC)  │
│  · Retention sweep + rate-limit reaper                       │
└──────────────────────────────────────────────────────────────┘

        external:  OpenRouter EU (LLM)  ·  Amazon SES (email)  ·  Sentry (EU)
```

All three Render services run the **same image** (`backend/Dockerfile`), differing only by
command. There is no `web` container and no one-shot `migrate` container — the SPA is
served by Pages, and migrations run as the API's `preDeployCommand`.

### System architecture and data residency

Updated 2026-12-07. Solid arrows carry user data; dashed arrows carry metadata or optional traffic.
Everything inside the "Europe" box stores or processes personal data in the EU/EEA (OpenRouter's
in-region guarantee also covers the UK and Switzerland). The "United States" box holds no career content.

```mermaid
flowchart LR
    user([Browser])

    subgraph EU["Europe"]
        direction LR
        subgraph CF["Cloudflare"]
            pages["Pages<br/>React SPA<br/>clarumen.com"]
            r2[("R2 · EU jurisdiction<br/>CV / letter PDF + DOCX")]
        end
        subgraph RENDER["Render · Frankfurt"]
            api["clarumen-api<br/>FastAPI · WeasyPrint<br/>preDeploy: alembic upgrade head"]
            worker["clarumen-worker<br/>assessment queue"]
            cron["clarumen-cron<br/>retention 03:00 UTC"]
            db[("Postgres 16 · clarumen-db<br/>data · job queue · rate limits<br/>sessions · analytics events")]
        end
        subgraph LLM["LLM path · ZDR endpoints only"]
            orEU["OpenRouter EU endpoint<br/>eu.openrouter.ai"]
            bedrock["Amazon Bedrock EU<br/>Sonnet 5.5"]
            vertex["Google Vertex EU<br/>Haiku 5.5"]
        end
        ses["Amazon SES<br/>eu-central-1<br/>magic links"]
        sentry["Sentry · EU<br/>errors, PII-scrubbed"]
    end

    subgraph US["United States"]
        orMeta["OpenRouter, Inc.<br/>account · billing · request metadata"]
        stripe["Stripe<br/>billing · currently off"]
    end

    rollback["Bedrock EU direct<br/>rollback: LLM_PROVIDER=bedrock"]

    user -->|HTTPS| pages
    user -->|"HTTPS · ja_session cookie"| api
    api --> db
    worker --> db
    cron --> db
    api --> r2
    api -->|"coach, tailoring, normaliser…"| orEU
    worker -->|assessments| orEU
    orEU --> bedrock
    orEU --> vertex
    orEU -.->|"tokens, cost, timing<br/>no user ids"| orMeta
    api --> ses
    api -.-> sentry
    worker -.-> sentry
    cron -.-> sentry
    api -.->|"checkout, when billing is on"| stripe
    api -.->|"not in use"| rollback
```

What the diagram encodes:

- **One image, three Render services.** Same `backend/Dockerfile`; only the start command differs.
- **Postgres does four jobs.** Data, the assessment queue (`FOR UPDATE SKIP LOCKED`), the shared rate limiter and server-side sessions. Product analytics are in-house events in the same database; there is no third-party analytics SDK.
- **LLM calls go through one function.** `agents/__init__.py::call()` (plus four documented bypass agents) builds a Messages API request; `LLM_PROVIDER` picks the transport. Each prompt kind is pinned to Haiku 5.5 or Sonnet 5.5 in `prompt_templates` (migration `0272`); OpenRouter picks the European endpoint.
- **The US boundary is metadata only.** OpenRouter stores per-request metadata and account records in the US; we send no user, session or account identifiers. Stripe receives billing data only once billing is switched on.

### Networking

```
Internet
  ├─ clarumen.com      → Cloudflare Pages (static SPA)
  └─ api.clarumen.com  → CNAME → clarumen-api.onrender.com
                          · DNS-only / grey on purpose — Render already
                            fronts the service with its own Cloudflare;
                            proxying ours on top risks Error 1000
                          → Render edge → uvicorn :8000
                          → Render Postgres (internal/private network only —
                                             external access blocked 2026-08-21)
```

Two origins, one registrable domain — which is what makes the auth cookie work:
`Domain=.clarumen.com` + `SameSite=lax` is same-*site*, so the cookie set by the API is
sent from the SPA origin. CORS must name the origin explicitly (`*` is invalid with
credentials) and echo `Access-Control-Allow-Credentials: true`.

### External dependencies at runtime

| Service | Used for | Required | Notes |
|---|---|---|---|
| **OpenRouter** (EU endpoint `eu.openrouter.ai`) | All LLM tasks | Yes | `LLM_PROVIDER=openrouter` since 2026-12-07. Anthropic SDK, Messages API; the EU base URL is enforced in code. Account set to zero-retention endpoints only. OpenRouter routes to **Amazon Bedrock EU** or **Google Vertex EU** (its sub-processors). Inference stays in Europe; OpenRouter's account and request metadata may be stored in the US. Rollback: `LLM_PROVIDER=bedrock` (direct Bedrock EU, 4.x models). Local dev: `LLM_PROVIDER=anthropic`. |
| **Cloudflare R2** (EU) | Rendered CV / cover-letter PDF + DOCX | Yes in cloud | `STORAGE_BACKEND=s3`. Load-bearing — Render's disk is ephemeral, so local storage would lose artefacts on every deploy. |
| **Render Postgres** | Everything persistent, incl. the job queue and rate-limit counters | Yes | |
| **Amazon SES** (`eu-central-1`) | Magic-link + notification email | Yes | Without it there is no way to log in. Replaced Resend 2026-09-23 — Resend stored full message content in the US, and a magic-link body is a live bearer credential. SES stores no message content at rest (no archiving configuration set), and no click tracking, so links are never rewritten. Same AWS account as the Bedrock rollback, separate send-only IAM key. |
| **Cloudflare Pages + DNS** | Serving the SPA, the zone | Yes | No longer optional — it *is* the frontend. |
| **Sentry** (EU) | Error reporting, all three services | No | Live 2026-08-22. PII-scrubbed, tokens redacted, tagged by `component`. The app boots without it, so still not *required*. |
