# Architecture

Clarumen is a self-hosted web application. Three long-running containers plus a one-shot migration runner. No external services at runtime except the Anthropic API and Resend (email).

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
│  migrate  (one-shot, exits after alembic upgrade head)  │
└─────────────────────────────────────────────────────────┘
```

## Key design decisions

- **Single-container backend** — FastAPI serves all API routes. No task queue, no separate worker. LLM calls are synchronous (acceptable at personal/small-team scale; a single LLM call takes 10–30s, which is fine for a human waiting at a browser).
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

### Job assessment

```
Browser → POST /api/jobs/{id}/assess
  api:
    1. Load job record
    2. Load career base (3 master CVs + achievements + positioning + personality)
    3. Build Anthropic request:
         - system block (career base) → cached across calls for same profile
         - user block (job text + assessment prompt template)
    4. Stream response, validate JSON against Pydantic schema
    5. Persist assessment_json, fit_score, tier to DB
    6. Return updated job
```

### CV PDF rendering

```
Browser → POST /api/jobs/{id}/render-pdf  {template_key}
  api:
    1. Load tailored_cv_md from job record
    2. Convert Markdown → HTML (markdown-it equivalent in Python)
    3. Apply template CSS (classic_executive or modern_minimalist)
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
