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

## Security

- The `api` and `db` containers are never exposed to the host network directly. Only `web` is exposed (on `WEB_PORT`).
- For external access, put a reverse proxy with HTTPS in front. Options: Cloudflare Tunnel, nginx with Certbot, Cloudflare Access.
- Magic-link auth provides application-level security. Cloudflare Access can add a second layer (blocks unauthenticated requests before they reach the app).
- Do not expose `WEB_PORT` directly to the public internet without HTTPS.
