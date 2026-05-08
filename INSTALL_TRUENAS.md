# Installation guide — TrueNAS Scale 24.10 (Electric Eel)

Target: install Job Applier as a Custom App via Docker Compose, with persistent storage on a ZFS dataset and the right permissions so containers can read/write their volumes without root.

TrueNAS Scale 24.10 runs Docker natively (replacing k3s). Custom Apps accept a docker-compose stack. This guide deploys via the **shell** (cleaner for compose stacks pulled from git); the same compose file also works in the **Apps → Custom App → YAML** UI.

---

## 1. Prerequisites

- TrueNAS Scale 24.10 ("Electric Eel") or later.
- Pool with free space (Postgres + PDFs + backups; budget 2-5 GB for a couple of years of use).
- Anthropic API key per profile.
- A way to access the box outside the LAN (Tailscale or reverse proxy with auth) — **do not expose port 8080 directly**.

---

## 2. Create the dataset

In **Storage → Datasets**, create a new dataset under your pool:

| Field | Value |
|---|---|
| Name | `apps/job-applier` (under pool, e.g. `tank/apps/job-applier`) |
| Dataset Preset | Generic |
| ACL Type | `POSIX` (simpler than NFSv4 for app data) |
| Case Sensitivity | Sensitive |

Then create three child datasets (or just subdirs — datasets give finer snapshot control):

- `tank/apps/job-applier/postgres`
- `tank/apps/job-applier/pdfs`
- `tank/apps/job-applier/backups`

Optional but recommended: enable **periodic snapshots** on `tank/apps/job-applier` (e.g. daily, retain 14 days) — gives you point-in-time recovery on top of the app's own pg_dump backups.

---

## 3. Set permissions on the dataset

The containers each run as different UIDs. The Postgres image we use (`postgres:16-alpine`) runs as **UID 70 / GID 70** (`postgres` user). The API container runs as root by default, which can write anywhere — so only `postgres/` is sensitive.

From the TrueNAS shell (System Settings → Shell), or via SSH as root:

```bash
DATA_ROOT=/mnt/tank/apps/job-applier   # change to your pool

# Postgres needs UID 70 ownership
chown -R 70:70 "$DATA_ROOT/postgres"
chmod 700 "$DATA_ROOT/postgres"

# pdfs and backups: writable by the app (running as root in container)
# If you later harden the API container to run as non-root, change UID accordingly.
chown -R root:root "$DATA_ROOT/pdfs" "$DATA_ROOT/backups"
chmod 755 "$DATA_ROOT/pdfs" "$DATA_ROOT/backups"
```

If you set ACL Type to NFSv4 instead of POSIX, use `setfacl` or the TrueNAS UI ACL editor to grant `apps` (UID 568) or root full control over each subdir. POSIX is simpler.

---

## 4. Get the code onto the box

Clone the repo to a non-pool location like `/root/job-applier` (compose files don't need to live on the dataset; only data does):

```bash
mkdir -p /root
cd /root
git clone https://github.com/wealthyparrot/job-applier.git
cd job-applier
```

If you don't want to install git, you can also `wget` a release tarball or upload the repo via SMB.

---

## 5. Configure environment

```bash
cp .env.example .env
nano .env
```

Required changes:

| Variable | Value |
|---|---|
| `POSTGRES_PASSWORD` | Strong random string (NOT the default) |
| `DB_URL` | Update to match the password: `postgresql+psycopg://jobapplier:<password>@db:5432/jobapplier` |
| `APP_SECRET` | 32-byte random hex — generate with `openssl rand -hex 32` |
| `BASE_URL` | The URL you'll reach the app on (e.g. `https://jobs.yourdomain.tld` or `http://truenas.local:8080`) |
| `WEB_PORT` | `8080` (or change if you have a port collision) |
| `DATA_ROOT` | Uncomment and set to `/mnt/tank/apps/job-applier` (or wherever the dataset is) |

Generate a secret:

```bash
openssl rand -hex 32
```

Verify the file:

```bash
cat .env | grep -E '^(APP_SECRET|POSTGRES_PASSWORD|DATA_ROOT|DB_URL)='
```

**Never commit `.env`.** It is in `.gitignore`.

---

## 6. Start the stack

Use both compose files: the base + the TrueNAS overlay (which redirects volumes to `$DATA_ROOT`):

```bash
docker compose -f docker-compose.yml -f docker-compose.truenas.yml up -d --build
```

First build takes 5-10 minutes (downloads Python image with WeasyPrint deps + node modules + builds frontend).

Verify everything is up:

```bash
docker compose ps
docker compose logs --tail=50 api
curl -s http://localhost:8080/api/health
# expect: {"status":"ok","db":"ok"}
```

You should see five containers:

| Service | State |
|---|---|
| `db` | running (healthy) |
| `migrate` | exited (0) — one-shot, expected |
| `api` | running |
| `web` | running |
| `backup` | running |

---

## 7. Expose the app safely

**Do not** punch port 8080 through your firewall. The app has no auth beyond a profile picker — anyone who reaches it can use any profile.

Pick one:

### Option A — Tailscale (simplest)

Install Tailscale on the TrueNAS box (Apps → Tailscale, official chart) and on your devices. Reach the app via the Tailscale hostname: `http://truenas:8080`. No port forwarding, no public exposure.

### Option B — Reverse proxy with auth (more flexible)

Use Authelia, Authentik, oauth2-proxy, or Cloudflare Access in front of an nginx/Traefik that proxies to `http://localhost:8080`. Add HTTPS via Let's Encrypt. Authenticate with your existing identity provider.

If you already run a reverse proxy on the TrueNAS box, just add an upstream for `http://localhost:8080` and gate it behind your auth layer.

### Option C — LAN only

If the app stays on your LAN, just access via `http://truenas.local:8080`. Make sure your router doesn't forward port 8080 to the WAN.

---

## 8. First-run check

Browse to your chosen URL. You should see the profile picker.

1. **Create new profile** → name, avatar, paste Anthropic API key.
2. *(Optional)* paste your current CV — the wizard derives 3 master variants. ~30 seconds.
3. Edit master CVs / achievements / positioning / prompts under **Strategy** as needed.
4. **Board** → **+ Add job** → paste a job ad. ~10 seconds to normalize.
5. Open the card → **Assess** → ~30 seconds → match/gap views populate.
6. **Tailor CV** → choose variant + template → render PDF.
7. **Interview prep** → generate.

---

## 9. Backups

The `backup` container runs nightly at **03:15 UTC** (cron inside the container):

- `pg_dump` of the entire DB → `${DATA_ROOT}/backups/db-YYYYMMDD-HHMMSS.sql.gz`
- `tar.gz` of `${DATA_ROOT}/pdfs` → `${DATA_ROOT}/backups/pdfs-YYYYMMDD-HHMMSS.tar.gz`
- 14-day retention (older files auto-deleted)

Verify it ran:

```bash
ls -lh /mnt/tank/apps/job-applier/backups/
docker compose logs backup
```

To force a run now:

```bash
docker compose exec backup /usr/local/bin/backup.sh
```

### Restore

```bash
cd /root/job-applier
./scripts/restore.sh /mnt/tank/apps/job-applier/backups/db-20260508-031500.sql.gz
```

The script gunzips and pipes into `psql` inside the running `db` container.

For PDFs: `tar -xzf pdfs-*.tar.gz -C /mnt/tank/apps/job-applier/`.

### Off-box backups

The `backups/` directory is on the same pool as live data — fine for app-level recovery, but useless if the pool dies. Add one of:

- TrueNAS replication task to a second box.
- TrueNAS Cloud Sync task to S3 / Backblaze B2 / rclone-supported target, scheduled after the nightly backup.
- ZFS send/receive to an offsite host.

---

## 10. Updates

```bash
cd /root/job-applier
git pull
docker compose -f docker-compose.yml -f docker-compose.truenas.yml up -d --build
```

`migrate` runs automatically before `api` starts. If a migration fails, `api` won't start — check `docker compose logs migrate`.

---

## 11. Troubleshooting

### Postgres won't start: "could not write lock file" / permission denied

`postgres/` directory not owned by UID 70. Fix:

```bash
docker compose down
chown -R 70:70 /mnt/tank/apps/job-applier/postgres
chmod 700 /mnt/tank/apps/job-applier/postgres
docker compose up -d
```

### API container exits with `LLMError: Profile has no API key`

Profile was created without an API key. Edit the profile (re-create it for now — there is no in-app key edit yet) and supply `sk-ant-...`.

### PDFs don't render: WeasyPrint font errors

The Python container installs `fonts-inter`, `fonts-source-sans-3`, `fonts-source-serif-pro`. If the build failed on font packages (Debian package names sometimes drift), edit `backend/Dockerfile` to substitute available font packages, or remove the font lines and rely on default fallbacks (CV will still render, just with system fonts).

### "address already in use" on port 8080

Change `WEB_PORT` in `.env` and restart:

```bash
docker compose down
# edit .env
docker compose up -d
```

### Resetting everything

```bash
docker compose down -v   # also removes named volumes (none in this setup, safe)
# data on the dataset survives — to wipe it too:
rm -rf /mnt/tank/apps/job-applier/postgres/*
rm -rf /mnt/tank/apps/job-applier/pdfs/*
docker compose up -d --build
```

---

## 12. Resource sizing

This is a single-user / family app. Realistic footprint:

| Resource | Steady state |
|---|---|
| RAM | ~400 MB (Postgres ~150, API ~150, web ~30, backup idle ~20) |
| CPU | Idle. Spikes for LLM calls are network-bound, not CPU-bound. |
| Disk | <100 MB DB after 100 jobs; PDFs ~200 KB each; backups grow ~10-20 MB/night |

You don't need to set CPU/memory limits. If you want to anyway, add `deploy.resources.limits` to each service in `docker-compose.truenas.yml`.

---

## 13. What I deliberately did not include

- **HTTPS termination inside the stack.** Your reverse proxy / Tailscale already handles this; bundling certbot would be redundant.
- **Built-in auth.** Out of scope for v1. Use the reverse-proxy auth layer.
- **Off-box backup automation.** Use TrueNAS replication or Cloud Sync — those are better tools than a hand-rolled rclone script.
- **TrueNAS Custom App YAML wrapper.** The plain compose stack is more portable and easier to debug. The Apps UI accepts compose YAML if you prefer that surface — paste `docker-compose.yml` + the overrides from `docker-compose.truenas.yml`.
