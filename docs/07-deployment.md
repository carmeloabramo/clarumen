# Deployment

> **⚠ PRODUCTION IS ON RENDER + CLOUDFLARE SINCE 2026-08-20.** The TrueNAS /
> docker-compose sections below are **historical** — kept for local development
> and as a record of how the stack used to run, **not** as a supported deployment
> target or a path back. The migration was a cutoff, not a fork. The NAS
> app containers are **stopped and must not be restarted** (any write there
> diverges from the cloud database and would be silently lost).

## ▶ Production topology — where everything lives and what deploys it

| Piece | Where | Deployed by |
|---|---|---|
| **Frontend (SPA)** | Cloudflare **Pages**, project `clarumen` → `https://clarumen.com` | Push to **`main`** → Pages builds `frontend/` (`npm run build` → `dist`) |
| **API** | Render web service `clarumen-api` → `https://api.clarumen.com` | Push to **`main`** → Docker build from `backend/Dockerfile` |
| **Worker** | Render background worker `clarumen-worker` (`python -m app.worker`) | Push to **`main`** |
| **Cron** | Render cron `clarumen-cron` (`python -m app.cron`, 03:00 UTC) | Push to **`main`** |
| **Database** | Render Postgres `clarumen-db` (Frankfurt, PG16) | `preDeployCommand: alembic upgrade head` on every API deploy |
| **Artefacts** (CV/cover-letter PDF+DOCX) | Cloudflare **R2** bucket `clarumen-artifacts` (EU) | Written at runtime, key `{account_id}/{filename}` |
| **LLM** | AWS **Bedrock** `eu-central-1` (`eu.anthropic.*`) | Runtime; `LLM_PROVIDER=bedrock` |
| **Email** | **Resend**, sender `noreply@clarumen.com` (EU region) | Runtime |
| **DNS** | Cloudflare zone `clarumen.com` (business account) | Manual |

**One rule: everything deploys from `main`.** All four Render/Pages services watch
`main` with auto-deploy on commit. **A push to `main` ships straight to production**
— there is no staging environment yet (B8). Config lives in `render.yaml` (Blueprint,
repo root); secrets are `sync: false` and set once in the Render **`clarumen-config`**
env group, never committed.

### DNS records that must not be broken

| Record | Value | Proxy | Why |
|---|---|---|---|
| `clarumen.com` | Cloudflare Pages | (Pages-managed) | Frontend |
| `api` CNAME | `clarumen-api.onrender.com` | **DNS-only / grey — do NOT proxy** | Render already fronts with its own Cloudflare; proxying ours on top risks Error 1000. This is also why `TRUST_CF_CONNECTING_IP=true` is safe. |
| `send` MX + TXT, `resend._domainkey` TXT | Resend (EU) | DNS-only | Magic-link email; breaking these kills login |
| `clarumen.com` MX ×5 + apex SPF TXT | Namecheap forwarding | DNS-only | Inbound mail. **Do not add a second apex SPF** — one per domain. |

### Gotchas learned during the cutover

- **`VITE_API_BASE` is baked in at build time.** Changing it needs a Pages *rebuild*,
  not a redeploy. Verify the value's **boundaries** in the built bundle
  (`cat -A`, not a bare `grep`) — a trailing space silently produces `/api%20/` → 404.
- **Deleting a DNS record before its replacement exists** leaves a no-answer window
  cached for the zone's SOA minimum (**1800s**). Test cutovers from a device on a
  different resolver before assuming breakage.
- **A proxied record hides its origin** — external `dig` returns Cloudflare's anycast
  IPs, not the real target. Trust the dashboard.
- **Migrations run only via the API service's `preDeployCommand`.** Never point a
  service at a branch whose migration chain is behind the live database — alembic
  fails with `Can't locate revision identified by 'NNNN'`.

### Rollback

`main` at the time of the cloud cutover is tagged **`nas-stable`** (commit `afb520b`) —
the last pristine NAS line. The tag is immutable, so it survives any future merge.
Verified pre-migration dump: `clarumen-backup-2026-08-19.dump` (NAS + owner's laptop,
sha256-matched). To go back: restore that dump into the NAS Postgres, `docker compose up`
the stack, and re-point DNS. See `docs/cloud-migration-status.md` for the full runbook.

## LLM residency — why Bedrock EU, and the precise claim to make

Rescued verbatim from `docs/11-cloud-architecture.md` when that document was marked
historical (2026-08-21). The surrounding stack in `docs/11` was abandoned, but this
reasoning is what actually shipped and is the load-bearing justification for the
residency posture cited in `docs/17` (EU AI Act) and `docs/18` (DPIA).

**AWS Bedrock for Claude.** Anthropic's direct API at `api.anthropic.com` is US-hosted (confirmed directly against Anthropic's own privacy FAQ, 2026: data is *routed* toward a preferred region but *stored* in the US by default — there is no self-serve EU-storage toggle on the direct API today), which contradicts the EU data-residency claim. Bedrock runs the same Anthropic models with EU-resident inference and processing — required for a defensible GDPR posture before public launch. Code change: swap the `anthropic` Python SDK for `boto3` Bedrock Runtime with the Anthropic Claude model IDs.

**Precision note on "`eu-central-1`."** For current-generation Claude models, Bedrock typically serves EU requests through a **cross-region inference profile** spanning several EU (and possibly Swiss, EEA-adjacent) data centers — Frankfurt, Ireland, Paris, Stockholm, Milan, Spain — not strictly single-Frankfurt-only invocation. All of these are GDPR-compliant EU/EEA-equivalent locations, so this doesn't weaken the residency posture, but "pin to `eu-central-1`" is shorthand, not a literal single-datacenter guarantee — verify at implementation time whether the specific chosen model ID supports true single-region invocation, and use the precise "EU inference profile" language (not "Frankfurt only") in the DPIA and any counsel-facing material. Contractually: AWS is Clarumen's data processor of record for Bedrock (its DPA auto-incorporates, no separate signature needed); Anthropic sits underneath as AWS's sub-processor — confirm Anthropic's presence on AWS's published sub-processor list at DPA-signing time (Art. 28(2)).

**Why not GCP Vertex AI or OpenRouter instead.** Both were re-evaluated (2026-08 provider review, see `docs/13-decisions.md`). Vertex AI offers EU multi-region/regional Claude endpoints that are roughly compliance-equivalent to Bedrock (same processor/sub-processor shape, same no-training guarantee) — not adopted because it would add a second cloud vendor relationship for zero compliance upside, given AWS is already in the stack for KMS. **OpenRouter is a clear no** for anything touching personal/career data: it's a US-based routing layer that is itself a data controller (not a pass-through), its DPA is gated behind an enterprise tier this stage of company won't qualify for, and it adds its own analytics sub-processors on top of whichever model ultimately serves the request — a second US intermediary touching career-coaching content that's plausibly special-category-adjacent. Same bucket as the Vercel AI Gateway (rejected on the same grounds in the original `docs/11` review): fine only for non-personal-data calls, never for coach/assess/tailoring.

**Status note (2026-08-21).** Live since 2026-08-20: `LLM_PROVIDER=bedrock`,
`AWS_REGION=eu-central-1`, logical model names remapped to `eu.anthropic.*` inference
profiles at the call boundary (`agents/__init__.py`; see `docs/05-agents.md` for the
table). Two of the follow-ups above are still open and gate DPA signature: read AWS's
**Bedrock-specific** service terms rather than the general GDPR whitepaper, and confirm
Anthropic's presence on AWS's published sub-processor list at signing (Art. 28(2)).

## System dependencies

The backend image needs `pandoc` installed (used by `pypandoc` for the markdown→DOCX export of tailored CVs and cover letters). On Debian/Ubuntu base images: `apt-get install -y pandoc`. The package is ~50MB. Without it, the `/jobs/{id}/cv/render` and `/jobs/{id}/cover-letter/render` endpoints return 500 with a clear "is pandoc installed on the server?" message — the rest of the app keeps working. WeasyPrint stays in use for PDF rendering.

## Local development

```bash
git clone https://github.com/wealthyparrot/clarumen.git
cd clarumen
cp .env.example .env
# Edit .env — at minimum set:
#   SESSION_SECRET=$(openssl rand -hex 32)
#   DATA_ENCRYPTION_KEY=$(openssl rand -hex 32)
#   RESEND_API_KEY=re_...
#   BASE_URL=http://localhost:8080
docker compose up --build -d
```

Open http://localhost:8080.

To rebuild after code changes:
```bash
docker compose up --build -d
```

To view logs:
```bash
docker compose logs -f api
docker compose logs -f web
```

## Generic NAS / Docker host

> **Legacy path.** The TrueNAS/NAS deploy files moved to `deploy/truenas/`
> in the Batch 6 cleanup. This whole deployment family is superseded by the
> cloud target (`docs/11-cloud-architecture.md`) at cutover; it remains the
> live production path until then.

Use `deploy/truenas/docker-compose.nas.yml`. Set `DATA_ROOT` to the path where datasets are mounted:

```bash
DATA_ROOT=/path/to/data \
  docker compose -f deploy/truenas/docker-compose.nas.yml up -d
```

Or add `DATA_ROOT` to your `.env` file.

## TrueNAS Scale 24.10

### 1. Create ZFS datasets

In TrueNAS UI → Storage → Datasets:

| Dataset | Pool | Purpose |
|---------|------|---------|
| `tank/apps/clarumen/postgres` | SSD pool | Postgres data — I/O sensitive |
| `tank/apps/clarumen/pdfs` | HDD pool | Generated CV PDFs |

Enable periodic ZFS snapshots on both (daily, 14-day retention).

### 2. Set permissions

For each dataset: Datasets → Permissions → Edit

| Field | postgres | pdfs |
|-------|----------|------|
| Owner | `apps` (UID 568) | `apps` (UID 568) |
| Group | `apps` (GID 568) | `apps` (GID 568) |
| Mode | `0700` | `0755` |
| Apply recursively | yes | yes |

Note: after first Postgres start, the `postgres/` directory will show owner `70:70` (the Postgres container's internal user). That's correct — leave it.

### 3. Generate secrets

```bash
openssl rand -base64 24   # POSTGRES_PASSWORD
openssl rand -hex 32      # SESSION_SECRET
openssl rand -hex 32      # DATA_ENCRYPTION_KEY
```

Store both in a password manager.

### 4. Install as Custom App

Apps → Discover Apps → Custom App → Install via YAML.

Paste `deploy/truenas/truenas-app.yaml` (kept locally, gitignored), then fill in:
- `SESSION_SECRET`
- `DATA_ENCRYPTION_KEY`
- `POSTGRES_PASSWORD`
- `RESEND_API_KEY`
- `BASE_URL`

Map the two datasets to the volume paths shown in the YAML.

### 5. Upgrades

Images are published to GHCR on every push to `main`.

> 🛟 **Step 0 — back up before any deploy that includes a migration.** The
> `migrate` sidecar runs `alembic upgrade head` on every `up -d`, the chain is
> forward-only, and migration `0033` is destructive with no downgrade — so
> restore-from-backup is the ONLY rollback for a bad migration. Before `up -d`,
> take a fresh dump in the same session (`pg_dump` to a second disk, or a ZFS
> snapshot of the postgres dataset) and note the current image digest so you
> can roll the containers back too. Skipping this is the difference between "we
> restored in 10 minutes" and "a tester's data is gone."

To upgrade:

```bash
# On the NAS (SSH) or via docker-compose
docker compose pull
docker compose up -d
```

Or use the TrueNAS App UI **Update** / **Roll Out** action — but note: **Roll Out recreates containers against the locally cached image; it does not pull.** Run an explicit `docker pull` (or `docker compose pull`) first, then Roll Out. Observed on the 2026-06-06 Stage 0 rollout: Roll Out without a prior pull left all three containers silently on the old image, with migration `0146` unapplied — everything "restarted successfully" on stale code.

> ⚠ **Trap**: `docker pull <image>` followed by `docker restart <container>` does **not** pick up the new image. The running container holds a frozen reference to the image hash it was created with; `restart` re-launches the same container, not a new one. To swap images, the container must be **recreated** — via `docker compose up -d` (compose detects the new image and recreates), or via the TrueNAS Apps UI Update / Roll Out action, or by `docker rm` + recreate manually.

> The diagnostic for this trap is:
> ```bash
> # Container's actual image hash:
> docker inspect <name> --format '{{.Image}}'
> # What :latest points to now:
> docker images <repo> --format '{{.ID}}' | head -1
> ```
> If those differ, the container is on the old image.

### 6. Assessment worker service

Since Stage 0 (2026-06-06, migration `0146`) assessments run in a dedicated `worker` container, not in the API process. Same image as `api`, entrypoint `python -m app.worker`. It claims rows from the `assessment_queue` table via `FOR UPDATE SKIP LOCKED` (per-account cap 2, global cap 4), runs threaded claim→execute loops, drains in-flight work on SIGTERM, and runs the lease reaper continuously (replacing the old startup orphan sweep). Scaling is `--scale worker=N` safe — claims are atomic.

API containers only **enqueue** (in the same transaction as the job write). If the worker service is missing from the stack, assessments enqueue and sit at `pending` forever.

> ⚠ **Trap**: the worker needs a real `ANTHROPIC_API_KEY`. With a placeholder key the queue machinery looks perfectly healthy — enqueue, claim, and lease all work — while every assessment fails with a clean 401 from the Anthropic API. Failure signature: jobs transition `pending → running → failed` within seconds, and `assessment_error` carries the auth error. Verify the key is the production one in the worker's environment, not just the API's.

**Post-rollout verification checklist** (run after every Roll Out):

1. Image hash match — the §5 diagnostic above, for `api`, `web`, **and** `worker`.
2. Migration applied — `docker exec <db> psql -U clarumen -c "SELECT version_num FROM alembic_version"` shows the expected head.
3. Worker alive — worker logs show the claim-loop heartbeat and reaper lines, no crash-loop.
4. End-to-end — enqueue one assessment (add a job) and watch it reach `succeeded`.

### 7. Reverse proxy / NPM `proxy_read_timeout`

On the current NAS, Nginx Proxy Manager (`ix-nginx-proxy-manager-npm-1`, jc21/nginx-proxy-manager 2.14.0) sits in front of `ix-clarumen-web-1` and routes `clarumen.<domain>` to it. NPM inherits nginx's default `proxy_read_timeout 60s` — historically the cutter on every long-running LLM call. **Post-2026-06-01 (commit `c33e687`) the synthesis endpoint streams via SSE, so the proxy is no longer in the critical path for synthesis specifically.** The configuration below is still required: regular agent endpoints (assessor, tailoring, normalizer, etc.) remain synchronous and hit the proxy timeout the moment any Anthropic call exceeds 60s.

**Required configuration** on the clarumen proxy host's Advanced tab → Custom Nginx Configuration:

```
proxy_read_timeout 300s;
proxy_send_timeout 300s;
send_timeout 300s;
```

How to apply:
1. NPM UI on port 81 → **Hosts** → **Proxy Hosts** → clarumen row → three-dot menu → **Edit**.
2. Click the **gear icon** (Advanced tab; renamed from "Advanced" in 2.14.0).
3. Paste the three directives into **Custom Nginx Configuration**.
4. **Save**. NPM regenerates the per-host config and reloads — no downtime.

Verify:
```bash
sudo docker exec ix-nginx-proxy-manager-npm-1 nginx -T 2>&1 | grep -B1 -A3 "proxy_read_timeout 300"
```

Should show the directive inside the server block for the clarumen virtual host.

**Why this isn't in the repo:** NPM's config lives in its container volume (the SQLite-backed admin DB), not in source. A future NAS rebuild — or a clean NPM container — would lose it unless reapplied here. Reapply as step 5.5 of any TrueNAS clarumen redeploy.

**Why 300s (not 60s, not 180s, not 600s):**
- Backend `httpx.Timeout(read=240s)` configured on the shared Anthropic clients in `agents/__init__.py::_get_async_client` and the synchronous client built inside `agents/__init__.py::call` is the next layer down. A proxy ceiling tighter than that means we'd 504 before httpx times out (different error class, worse UX). 300s gives a 60s buffer above httpx.
- Synthesis is now streamed (SSE) so the 300s ceiling does not gate synthesis — bytes flow throughout the call regardless of total duration. Synchronous agents (assessor, tailoring, normalizer, classifier, etc.) typically complete in <30s; the 300s ceiling exists as headroom for them rather than for synthesis.
- Going past 300s would start masking real LLM hangs — if a synchronous agent ever exceeds 300s, that's signal to either bump its `thinking_effort` down or convert the endpoint to SSE (the streaming pattern documented in `docs/05-agents.md`), not to extend the proxy ceiling further.
- The Anthropic SDK has `max_retries=0` configured globally (commit `243d536`), so the `httpx_read × (1 + max_retries)` multiplier that previously could push wall time to 3× the httpx value no longer applies. The layering is now strictly `NPM 300s > httpx 240s > Anthropic actual`.

Direct port `0.0.0.0:38080->80/tcp` on `ix-clarumen-web-1` exposes the app bypassing NPM. Local-network access via that port hits `clarumen-web`'s own nginx (`proxy_read_timeout 120s` per `frontend/nginx.conf`) without NPM in the path; useful for diagnostic but not the canonical user-facing surface.

## Backups

**Database:**
- ZFS snapshots (TrueNAS native, recommended) — crash-consistent, can be taken while Postgres is running.
- Alternatively: `pg_dump clarumen | gzip > backup-$(date +%Y%m%d).sql.gz`

**PDFs:**
- ZFS snapshots of the `pdfs` dataset.
- Or: `tar -czf pdfs-$(date +%Y%m%d).tar.gz /data/pdfs`

**Restore:**
```bash
# Restore database from pg_dump backup
gunzip -c backup-YYYYMMDD.sql.gz | psql -U clarumen clarumen
```

### Off-NAS copy (Bucket A A12)

ZFS snapshots on a single NAS protect against accidental deletes and corruption but not against array loss, theft, or ransomware. Keep a second copy off the NAS.

**Simplest option** — nightly `pg_dump` rsynced to a USB-attached disk on the NAS host:

```bash
# Add to root crontab on the NAS (one line)
30 02 * * *  pg_dump clarumen | gzip > /mnt/usb-backup/clarumen/db-$(date +\%Y\%m\%d).sql.gz
```

**Off-site option** — encrypt-and-upload to Backblaze B2 EU (or any S3-compatible bucket) via `rclone`:

```bash
# .env additions (also documented in docs/08-environment.md):
#   BACKUP_RCLONE_REMOTE=b2-eu:clarumen-backups
#   BACKUP_RCLONE_PATH=clarumen-prod

# Nightly cron:
30 02 * * *  pg_dump clarumen | gzip | \
             rclone rcat ${BACKUP_RCLONE_REMOTE}/${BACKUP_RCLONE_PATH}/db-$(date +\%Y\%m\%d).sql.gz
```

Retention: keep ≥14 daily off-NAS dumps. `rclone delete --min-age 30d` once a week to prune.

### Restore drill (Bucket A A11)

A backup that has never been restored is theatre. Run this drill **before UAT** and re-run quarterly. Time each step; document the measured RTO + RPO in this section so the procedure is muscle memory before the first real restore.

```bash
# 1. Pick a recent `pg_dump.gz` and copy it to a scratch host (NOT prod).
#    Use the second-most-recent dump so the most-recent stays untouched.

# 2. Spin a throwaway Postgres + run the restore. Time each step.
docker run -d --name clarumen-restore-test \
    -e POSTGRES_PASSWORD=throwaway \
    -e POSTGRES_DB=clarumen \
    -e POSTGRES_USER=clarumen \
    postgres:16
# Wait until ready (~10s):
until docker exec clarumen-restore-test pg_isready -U clarumen; do sleep 1; done

time gunzip -c db-YYYYMMDD.sql.gz | \
    docker exec -i clarumen-restore-test psql -U clarumen clarumen

# 3. Sanity-check the restored data:
docker exec clarumen-restore-test psql -U clarumen -c \
    "SELECT count(*) FROM accounts; SELECT max(created_at) FROM accounts;"

# 4. Tear down.
docker rm -f clarumen-restore-test
```

**Recorded drill results** (update on each execution):

| Date | RTO (full restore) | RPO (data loss window) | Notes |
|---|---|---|---|
| YYYY-MM-DD | _Xh Xm_ | _Xh_ | _operator + observations_ |

(The first row will be filled in when the operator runs the pre-UAT drill.)

## Observability

### Structured logging (Bucket A A13)

The API emits structured JSON logs via `structlog` (see `backend/app/main.py::_configure_structlog`). Each request gets a `request_id` (uuid4 prefix) and a resolved `account_id` (if the session cookie decodes) bound into the structlog context, so every log line emitted during the request carries both fields. The middleware also adds `path` and `method`.

Set `LOG_FORMAT=json` in production. **Currently unset on Render** — the `clarumen-config` env group in `render.yaml` omits it, so production emits human-readable `ConsoleRenderer` output rather than JSON. Add it to the env group when log ingestion is wired up. Local dev defaults to `structlog.dev.ConsoleRenderer` (human-readable key=value). `LOG_LEVEL` defaults to `INFO`; set to `DEBUG` for verbose tracing.

Existing `logging.getLogger(__name__)` callers across the codebase automatically render through the structlog pipeline via the stdlib bridge — no per-module rewrites needed. The X-Request-ID header is echoed back on every response for client-side correlation.

### Uptime monitor (Bucket A A14)

**`GET /api/health` is liveness-only.** It returns `{"status":"ok"}` and does **not** touch the database (`backend/app/api/health.py`). That is deliberate: the endpoint is unauthenticated and reachable through the edge, so a `SELECT 1` there would be a free way for anyone to make the API hit Postgres on every request. The deep checks (DB, queue, LLM) live behind the admin-gated `/admin/health`.

> ⚠ **An uptime monitor on `/api/health` therefore does not detect a database outage** — the API answers 200 with Postgres down. Closing that gap needs a probe with an admin session against `/admin/health`, or an alert on Render's Postgres metrics. Neither is set up today.

Render already probes this path (`healthCheckPath: /api/health` in `render.yaml`), but that only gates deploys and restarts unhealthy instances — **it never notifies anyone**. It is not a substitute for an external monitor.

**Recommended**: [Better Stack](https://betterstack.com/) free tier — 10 monitors, email + SMS escalation. Two monitors on a 1-min interval, treating any 5xx or connection timeout as downtime:

| Monitor | URL | Catches |
|---|---|---|
| API | `https://api.clarumen.com/api/health` | Render service or edge failure |
| SPA | `https://clarumen.com` | Cloudflare Pages failure, independently of the API |

Note the API host: `BASE_URL` is the **SPA** origin (`clarumen.com`), which serves no `/api` route — pointing a monitor at `BASE_URL/api/health` would silently probe the SPA's catch-all, not the API.

### pg_stat_statements (Bucket A A16)

Migration `0094_pg_stat_statements` loads the extension. **Operator prerequisite (one-time)**: add `shared_preload_libraries = 'pg_stat_statements'` to `postgresql.conf` and restart Postgres BEFORE running `alembic upgrade head` for the first time. Without this, the migration succeeds but the views return zero rows.

For TrueNAS Custom Apps, the simplest path is to add `command: ["postgres", "-c", "shared_preload_libraries=pg_stat_statements"]` to the Postgres service in the deployment YAML, then redeploy.

Useful queries once loaded:

```sql
-- Top 10 slowest queries by total time
SELECT substring(query, 1, 80) AS q, calls, mean_exec_time::int AS avg_ms,
       (total_exec_time/1000)::int AS total_s
  FROM pg_stat_statements
 ORDER BY total_exec_time DESC LIMIT 10;

-- Reset stats (after a deploy or to start a fresh window)
SELECT pg_stat_statements_reset();
```

## Security

- The `api` and `db` containers are never exposed to the host network directly. Only `web` is exposed (on `WEB_PORT`).
- For external access, put a reverse proxy with HTTPS in front. Options: Cloudflare Tunnel, nginx with Certbot, Cloudflare Access.
- Magic-link auth provides application-level security. Cloudflare Access can add a second layer (blocks unauthenticated requests before they reach the app).
- Do not expose `WEB_PORT` directly to the public internet without HTTPS.
