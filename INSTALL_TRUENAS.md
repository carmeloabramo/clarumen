# Installation guide — TrueNAS Scale 24.10 (Electric Eel)

Install Job Applier as a Custom App on TrueNAS Scale 24.10. Persistent storage on a ZFS dataset, lifecycle managed via the Apps UI.

The app needs three custom images (api, web, backup). TrueNAS Custom App YAML doesn't accept `build:` directives, so you build the images **once** via SSH, then drive everything from the UI. Upgrades are: `git pull` + rebuild + restart-from-UI.

---

## 1. Prerequisites

- TrueNAS Scale 24.10 ("Electric Eel") or later.
- Pool with free space (budget 2-5 GB for a couple of years of use).
- Anthropic API key (entered later, per profile, inside the app — not in this YAML).
- A way to access the box outside the LAN: **Tailscale** (recommended), or a reverse proxy with auth (Authelia / Authentik / Cloudflare Access). **Do not expose port 8080 directly to the internet** — the app has no built-in auth.

---

## 2. Create the dataset

Storage → Datasets → create under your pool, e.g. `tank/apps/job-applier`:

| Field | Value |
|---|---|
| Name | `apps/job-applier` |
| Dataset Preset | Generic |
| ACL Type | `POSIX` |
| Case Sensitivity | Sensitive |

Then create three child datasets (or just subdirs — datasets give finer snapshot control):

- `tank/apps/job-applier/postgres`
- `tank/apps/job-applier/pdfs`
- `tank/apps/job-applier/backups`

Optional: enable periodic snapshots on `tank/apps/job-applier` (e.g. daily, retain 14 days) for point-in-time recovery on top of the app's own pg_dump backups.

---

## 3. Set permissions (UI)

For each of the four datasets you just created (`job-applier` and its three children), set ownership via the UI:

Datasets → select the dataset → **Permissions** card → **Edit**:

| Field | Value |
|---|---|
| Owner | `apps` (UID 568) |
| Owner group | `apps` (GID 568) |
| Apply Owner / Apply Group | both checked |
| Access Mode | `0755` for `pdfs` and `backups`; `0700` for `postgres` |
| Apply permissions recursively | checked |

Save. Repeat for each child dataset. (If you used subdirectories instead of child datasets, set permissions only on the parent and check "Apply recursively" — that propagates to subdirs.)

**Heads-up about the `postgres/` directory:** the `postgres:16-alpine` image runs its entrypoint as root, then automatically chowns the data dir to UID 70 (its built-in `postgres` user) before dropping privileges. After the first start, the directory will show owner `70:70`, not `apps:apps` — that's expected and correct. Leave it alone afterwards. The 568 you set in the UI is just so the host filesystem has a sensible default before Postgres takes over.

`pdfs/` and `backups/` stay `apps:apps` (568) — both the API and backup containers run as root inside their containers and can write to those dirs regardless.

---

## 4. Build the three custom images (one-time SSH step)

This is the only command-line step. Everything else is in the UI.

```bash
mkdir -p /root && cd /root
git clone https://github.com/wealthyparrot/job-applier.git
cd job-applier
sh scripts/build-images.sh
```

The script tags three local images: `jobapplier/api:latest`, `jobapplier/web:latest`, `jobapplier/backup:latest`. The Custom App YAML in step 6 references these tags.

Verify:

```bash
docker images | grep ^jobapplier/
```

You should see three rows.

---

## 5. Generate secrets

Two values you'll paste into the Custom App YAML:

```bash
# Postgres password (any strong string)
openssl rand -base64 24

# APP_SECRET — used to encrypt API keys at rest and sign session cookies
openssl rand -hex 32
```

Save both somewhere safe (password manager). Rotating `APP_SECRET` later invalidates all stored API keys, and you'd have to re-enter them per profile.

---

## 6. Install the Custom App

Apps → **Discover Apps** → **Custom App** → **"Install via YAML"** (or **Custom App → YAML**, depending on TrueNAS UI version).

| Field | Value |
|---|---|
| Application Name | `job-applier` |
| YAML | paste the block below |

```yaml
services:
  db:
    image: postgres:16-alpine
    restart: unless-stopped
    environment:
      POSTGRES_USER: jobapplier
      POSTGRES_PASSWORD: CHANGE_ME_strong_random
      POSTGRES_DB: jobapplier
    volumes:
      - /mnt/tank/apps/job-applier/postgres:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U jobapplier -d jobapplier"]
      interval: 5s
      timeout: 5s
      retries: 10

  migrate:
    image: jobapplier/api:latest
    environment:
      DB_URL: postgresql+psycopg://jobapplier:CHANGE_ME_strong_random@db:5432/jobapplier
      APP_SECRET: CHANGE_ME_32_byte_hex
      BASE_URL: http://truenas.local:8080
    command: ["alembic", "upgrade", "head"]
    depends_on:
      db:
        condition: service_healthy
    restart: "no"

  api:
    image: jobapplier/api:latest
    environment:
      DB_URL: postgresql+psycopg://jobapplier:CHANGE_ME_strong_random@db:5432/jobapplier
      APP_SECRET: CHANGE_ME_32_byte_hex
      BASE_URL: http://truenas.local:8080
      PDF_DIR: /data/pdfs
    volumes:
      - /mnt/tank/apps/job-applier/pdfs:/data/pdfs
    depends_on:
      db:
        condition: service_healthy
      migrate:
        condition: service_completed_successfully
    restart: unless-stopped

  web:
    image: jobapplier/web:latest
    ports:
      - "8080:80"
    depends_on:
      - api
    restart: unless-stopped

  backup:
    image: jobapplier/backup:latest
    environment:
      POSTGRES_HOST: db
      POSTGRES_USER: jobapplier
      POSTGRES_PASSWORD: CHANGE_ME_strong_random
      POSTGRES_DB: jobapplier
    volumes:
      - /mnt/tank/apps/job-applier/pdfs:/data/pdfs:ro
      - /mnt/tank/apps/job-applier/backups:/backups
    depends_on:
      db:
        condition: service_healthy
    restart: unless-stopped
```

Before clicking Install, edit the YAML in the textarea to substitute the placeholders:

- `CHANGE_ME_strong_random` → the Postgres password from step 5 (appears in **4 places** — `db.environment`, `migrate.environment.DB_URL`, `api.environment.DB_URL`, `backup.environment`). All four must match.
- `CHANGE_ME_32_byte_hex` → the APP_SECRET from step 5 (appears in 2 places — `migrate` and `api`).
- `BASE_URL` → your reverse-proxy URL or Tailscale hostname (e.g. `https://jobs.yourdomain.tld` or `http://truenas:8080`).
- Volume host paths → adjust if your dataset isn't at `/mnt/tank/apps/job-applier`.
- Port `8080:80` → change the host port if 8080 is taken.

Click **Install**. TrueNAS pulls `postgres:16-alpine`, uses your local `jobapplier/*` images, runs `migrate` once, then starts the rest.

---

## 7. Verify

In Apps → `job-applier` → look at the containers tab. You should see:

| Container | State |
|---|---|
| `db` | running (healthy after ~10s) |
| `migrate` | exited 0 (one-shot, expected) |
| `api` | running |
| `web` | running |
| `backup` | running |

From the TrueNAS shell:

```bash
curl -s http://localhost:8080/api/health
# expect: {"status":"ok","db":"ok"}
```

If `api` is restarting, click into it → Logs. Most common cause: password mismatch between `db` and `api`/`migrate`/`backup` env vars.

---

## 8. Expose the app safely

Pick one. **Do not** punch port 8080 through your router to the internet.

### Option A — Tailscale (simplest)

Install Tailscale on TrueNAS (Apps → Tailscale chart) and on your devices. Reach the app at `http://truenas:8080` over the Tailscale network. No public exposure, no proxy needed.

### Option B — Reverse proxy with auth

Put nginx/Traefik/Caddy in front of `localhost:8080` with HTTPS (Let's Encrypt) and auth (Authelia, Authentik, oauth2-proxy, Cloudflare Access). If you already run a reverse proxy on the box, just add an upstream pointing at `127.0.0.1:8080` and gate it behind your existing auth layer.

### Option C — LAN only

Reach via `http://truenas.local:8080` from inside your LAN. Make sure your router doesn't forward 8080 to WAN.

---

## 9. First-run flow

Open the app URL in your browser:

1. **Create new profile** — name, avatar, paste your Anthropic API key (`sk-ant-...`).
2. *(Optional)* paste your existing CV — the wizard splits it into 3 master variants. ~30s.
3. Edit the Strategy library: master CVs / achievements / positioning / prompt templates.
4. **Board** → **+ Add job** → paste a job ad text. Source URL is optional. ~10s for normalization.
5. Open the card → **Assess** → ~30s → match/gap views populate.
6. **Tailor CV** → choose variant + template → render PDF → preview + download.
7. **Interview prep** → generate.

---

## 10. Backups

The `backup` container runs nightly at **03:15 UTC** (cron inside the container):

- `pg_dump` of the entire DB → `${DATA_ROOT}/backups/db-YYYYMMDD-HHMMSS.sql.gz`
- `tar.gz` of `${DATA_ROOT}/pdfs` → `${DATA_ROOT}/backups/pdfs-YYYYMMDD-HHMMSS.tar.gz`
- 14-day retention — older files auto-deleted.

Verify a backup ran:

```bash
ls -lh /mnt/tank/apps/job-applier/backups/
docker logs $(docker ps -qf name=backup)
```

Force a run now (from the TrueNAS shell):

```bash
docker exec $(docker ps -qf name=backup) /usr/local/bin/backup.sh
```

### Restore

From the TrueNAS shell:

```bash
gunzip -c /mnt/tank/apps/job-applier/backups/db-20260508-031500.sql.gz \
  | docker exec -i $(docker ps -qf name=db) psql -U jobapplier -d jobapplier
```

PDFs: `tar -xzf /mnt/tank/apps/job-applier/backups/pdfs-*.tar.gz -C /mnt/tank/apps/job-applier/`.

### Off-box backups

The `backups/` directory is on the same pool as live data — fine for app-level recovery, useless if the pool dies. Add one:

- TrueNAS replication task → second TrueNAS box.
- TrueNAS Cloud Sync → S3 / Backblaze B2 / rclone-supported target, scheduled after 03:15 UTC.
- ZFS send/receive to an offsite host.

---

## 11. Updates

```bash
cd /root/job-applier
git pull
sh scripts/build-images.sh   # rebuilds with same `latest` tags
```

Then in the Apps UI: `job-applier` → **Stop**, then **Start** (or **Restart**). It picks up the rebuilt images. `migrate` runs first; if it fails, `api` won't start — check the `migrate` container logs in the UI.

If a major version of the schema is introduced and you want a safety net first, take a manual backup before restarting:

```bash
docker exec $(docker ps -qf name=backup) /usr/local/bin/backup.sh
```

---

## 12. Troubleshooting

### `api` container restarting in a loop

Almost always: password mismatch between `db` and the other services. Stop the app, edit the YAML in the UI (Apps → job-applier → Edit), make sure the Postgres password is identical in all four `environment:` blocks, save, restart.

### Postgres won't start: "could not write lock file" / permission denied

`postgres/` directory was created with the wrong owner *and* something is preventing the entrypoint's chown. Stop the app, then:

```bash
chown -R 70:70 /mnt/tank/apps/job-applier/postgres
chmod 700 /mnt/tank/apps/job-applier/postgres
```

Restart the app.

### "Profile has no API key" when running assessment

Profile was created without pasting `sk-ant-...`. There is no in-app key edit yet — recreate the profile (data isolation per profile, so other profiles are unaffected; the empty one is just dropped).

### PDFs don't render (WeasyPrint font errors)

The api image installs `fonts-inter`, `fonts-source-sans-3`, `fonts-source-serif-pro`. If those packages drift on Debian and the `docker build` failed at apt-install, the image won't have built. Edit `backend/Dockerfile` to substitute available font names, or remove the font lines (CV will render with default fonts).

### Port 8080 already in use

Edit the YAML in the UI: change `8080:80` to e.g. `8090:80`. Restart.

### Resetting everything

In the UI: Apps → job-applier → **Delete**. Confirm. Then on the host:

```bash
rm -rf /mnt/tank/apps/job-applier/postgres/*
rm -rf /mnt/tank/apps/job-applier/pdfs/*
# leave backups/ unless you really want a fresh start
```

Reinstall via the YAML.

---

## 13. Resource sizing

| Resource | Steady state |
|---|---|
| RAM | ~400 MB (Postgres ~150, API ~150, web ~30, backup idle ~20) |
| CPU | Idle. LLM calls are network-bound. |
| Disk | <100 MB DB after 100 jobs; PDFs ~200 KB each; backups ~10-20 MB/night |

You don't need CPU/memory limits.

---

## 14. SSH-only alternative

If you'd rather skip the Apps UI entirely and run pure docker-compose, see the README quickstart and the `docker-compose.yml` + `docker-compose.truenas.yml` files. The YAML method in this guide is just a UI-friendly wrapper around the same containers.

---

## 15. What I deliberately left out

- **HTTPS termination inside the stack** — your reverse proxy / Tailscale handles this; bundling certbot would be redundant.
- **Built-in auth** — out of scope for v1. Use the reverse-proxy auth layer or Tailscale.
- **Off-box backup automation** — TrueNAS replication / Cloud Sync are better than a hand-rolled rclone script.
- **Image registry (GHCR/Docker Hub)** — not used; images stay local. If you maintain multiple TrueNAS boxes or want CI to publish images, pushing to GHCR is a small change to `scripts/build-images.sh`.
