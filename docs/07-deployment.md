# Deployment

Three deployment targets. All use docker-compose.

## System dependencies

The backend image needs `pandoc` installed (used by `pypandoc` for the markdown→DOCX export of tailored CVs and cover letters). On Debian/Ubuntu base images: `apt-get install -y pandoc`. The package is ~50MB. Without it, the `/jobs/{id}/cv/render` and `/jobs/{id}/cover-letter/render` endpoints return 500 with a clear "is pandoc installed on the server?" message — the rest of the app keeps working. WeasyPrint stays in use for PDF rendering.

## Local development

```bash
git clone https://github.com/wealthyparrot/clarumen.git
cd clarumen
cp .env.example .env
# Edit .env — at minimum set:
#   APP_SECRET=$(openssl rand -hex 32)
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

Use `docker-compose.nas.yml`. Set `DATA_ROOT` to the path where datasets are mounted:

```bash
DATA_ROOT=/path/to/data \
  docker compose -f docker-compose.nas.yml up -d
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
openssl rand -hex 32      # APP_SECRET
```

Store both in a password manager.

### 4. Install as Custom App

Apps → Discover Apps → Custom App → Install via YAML.

Paste `truenas-app.yaml` (kept locally, gitignored), then fill in:
- `APP_SECRET`
- `POSTGRES_PASSWORD`
- `RESEND_API_KEY`
- `BASE_URL`

Map the two datasets to the volume paths shown in the YAML.

### 5. Upgrades

Images are published to GHCR on every push to `main`. To upgrade:

```bash
# On the NAS (SSH) or via docker-compose
docker compose pull
docker compose up -d
```

Or use the TrueNAS App UI **Update** / **Roll Out** action. That triggers a full container recreate against the freshly-pulled `:latest`.

> ⚠ **Trap**: `docker pull <image>` followed by `docker restart <container>` does **not** pick up the new image. The running container holds a frozen reference to the image hash it was created with; `restart` re-launches the same container, not a new one. To swap images, the container must be **recreated** — via `docker compose up -d` (compose detects the new image and recreates), or via the TrueNAS Apps UI Update / Roll Out action, or by `docker rm` + recreate manually.

> The diagnostic for this trap is:
> ```bash
> # Container's actual image hash:
> docker inspect <name> --format '{{.Image}}'
> # What :latest points to now:
> docker images <repo> --format '{{.ID}}' | head -1
> ```
> If those differ, the container is on the old image.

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

Set `LOG_FORMAT=json` in production (NAS, future Fly.io). Local dev defaults to `structlog.dev.ConsoleRenderer` (human-readable key=value). `LOG_LEVEL` defaults to `INFO`; set to `DEBUG` for verbose tracing.

Existing `logging.getLogger(__name__)` callers across the codebase automatically render through the structlog pipeline via the stdlib bridge — no per-module rewrites needed. The X-Request-ID header is echoed back on every response for client-side correlation.

### Uptime monitor (Bucket A A14)

Register `/health` (returns `{"status":"ok","db":"ok"}` after `SELECT 1`) with an external monitor on a 1-min interval that pages the founder.

**Recommended (self-hosted)**: deploy [Uptime Kuma](https://github.com/louislam/uptime-kuma) as a Docker container next to the existing apps on the NAS. One container, ~50 MB, single-page-app UI on port 3001.

**Recommended (hosted)**: [Better Stack](https://betterstack.com/) free tier — 10 monitors, email + SMS escalation. Register the public BASE_URL `/api/health` endpoint (the FastAPI router prefixes `/api` to every route).

Both options ping `/api/health`; both treat any 5xx or a connection timeout as a downtime event. The endpoint hits the DB with `SELECT 1` so DB-down counts as service-down (correct).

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
