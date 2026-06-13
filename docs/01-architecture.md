# Architecture

Clarumen is a self-hosted web application. Four long-running containers plus a one-shot migration runner. No external services at runtime except the Anthropic API and Resend (email).

## Containers

```
┌─────────────────────────────────────────────────────────┐
│  Browser                                                │
└────────────────────┬────────────────────────────────────┘
                     │ HTTPS (443 / Cloudflare proxy)
┌────────────────────▼────────────────────────────────────┐
│  web  (nginx)                                           │
│  · Serves the React SPA (static build)                  │
│  · Proxies /api/* → api:8000                            │
└────────────────────┬────────────────────────────────────┘
                     │ HTTP (internal network)
┌────────────────────▼────────────────────────────────────┐
│  api  (FastAPI / uvicorn, port 8000)                    │
│  · Auth, profiles, jobs, strategy, career base          │
│  · LLM agent orchestration (Anthropic SDK)              │
│  · PDF rendering (WeasyPrint, in-process)               │
│  · Magic-link email (Resend, via httpx)                 │
└──────┬──────────────────────────────┬───────────────────┘
       │                              │
┌──────▼──────┐            ┌──────────▼──────────┐
│  db         │            │  /data/pdfs volume   │
│  Postgres 16│            │  Generated CV PDFs   │
└─────────────┘            └──────────────────────┘

┌─────────────────────────────────────────────────────────┐
│  worker  (python -m app.worker, same image as api)      │
│  · Claims assessment_queue rows (SKIP LOCKED)           │
│  · Runs the Opus assessment calls                       │
│  · Lease reaper (continuous); SIGTERM drain             │
│  · Scales: --scale worker=N                             │
└────────────────────┬────────────────────────────────────┘
                     │ (db, internal network)

┌─────────────────────────────────────────────────────────┐
│  migrate  (one-shot, exits after alembic upgrade head)  │
└─────────────────────────────────────────────────────────┘
```

## Key design decisions

- **API + worker, queue in Postgres** — FastAPI serves all API routes; interactive LLM calls (tailoring, coach, etc.) stay synchronous in the request (a human is waiting at a browser). Assessments are the exception since Stage 0 (2026-06-06): the API enqueues into the `assessment_queue` table (same transaction as the job write) and a dedicated worker container claims rows via `FOR UPDATE SKIP LOCKED` — durable across restarts, per-account fairness caps, no Redis or broker needed. See the 2026-06-06 Stage 0 ADR in `docs/13-decisions.md`.
- **No Redis** — sessions use signed HTTP-only cookies (itsdangerous). No session store needed.
- **PDF in-process** — WeasyPrint runs inside the `api` container. No separate render service.
- **Two-cookie auth** — one long-lived cookie for account session, one short-lived cookie for active profile. See [`06-auth.md`](./06-auth.md).

See [`decisions/`](./decisions/README.md) for the full rationale behind each major choice.

## Request flows

### Authentication (magic link)

```
Browser          web (nginx)      api              Resend         DB
   │                │              │                  │            │
   │ POST /api/auth/request        │                  │            │
   │────────────────►──────────────►                  │            │
   │                │              │ find/create account           │
   │                │              │────────────────────────────────►
   │                │              │ generate token, store hash    │
   │                │              │ send magic-link email         │
   │                │              │────────────────►              │
   │ 200 {"ok":true}◄──────────────◄                  │            │
   │                │              │                  │            │
   │ GET /api/auth/verify?token=…  │                  │            │
   │────────────────►──────────────►                  │            │
   │                │              │ hash token, validate, mark used
   │                │              │────────────────────────────────►
   │ 302 /select-profile           │                  │            │
   │ Set-Cookie: account_session   │                  │            │
   ◄──────────────────────────────◄                  │            │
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
    3. Build Anthropic request:
         - system block (career base) → cached across calls for same profile
         - user block (job text + assessment prompt template)
    4. Call Opus, validate JSON against Pydantic schema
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
    5. Write to /data/pdfs/{profile_id}/{job_id}.pdf
    6. Return {pdf_url}
```

## Networking

In production (TrueNAS + Cloudflare):

```
Internet → Cloudflare (proxy + SSL termination)
         → NAS reverse proxy or direct port forward
         → web container :443
         → api container :8000 (internal only, never exposed)
         → db container :5432 (internal only, never exposed)
```

`COOKIE_SECURE` is set dynamically from the incoming request — HTTPS requests get `Secure` cookies automatically. See [`06-auth.md`](./06-auth.md).

## External dependencies at runtime

| Service | Used for | Required |
|---------|----------|----------|
| Anthropic API | All LLM tasks | Yes (per profile) |
| Resend | Magic-link emails | Yes |
| Cloudflare (optional) | SSL, DNS, proxy | No — any HTTPS setup works |
