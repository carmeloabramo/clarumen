# Installation guide — TrueNAS Scale 24.10 (Electric Eel)

Install Job Applier as a Custom App on TrueNAS Scale 24.10. Persistent storage on ZFS datasets, lifecycle managed via the Apps UI. Backups handled externally via ZFS snapshots + rsync tasks.

Container images (`api`, `web`) are published to GHCR by GitHub Actions on every push to `main` and on tagged releases. The TrueNAS Custom App pulls them by tag — no SSH, no local build. Upgrades are: change the tag in the UI (or just restart if you track `:latest`).

---

## 1. Prerequisites

- TrueNAS Scale 24.10 ("Electric Eel") or later.
- Two pools (recommended): an SSD pool for the database, an HDD pool for generated PDFs. A single pool also works.
- Anthropic API key (entered later, per profile, inside the app — not in this YAML).
- A reverse proxy for any non-LAN exposure. **Do not expose the web port directly to the internet** — the app has no built-in auth.

---

## 2. Create the datasets

Storage → Datasets. Create one dataset on each pool:

| Dataset | Pool | Purpose |
|---|---|---|
| `tank/apps/job-applier/postgres` | tank | Postgres data dir — random I/O, latency-sensitive |
| `tank/apps/job-applier/pdfs` | tank | Generated CV PDFs — cold, sequential |

Settings for each:

| Field | Value |
|---|---|
| Dataset Preset | Generic |
| ACL Type | `POSIX` |
| Case Sensitivity | Sensitive |

Enable periodic ZFS snapshots on both datasets (Data Protection → Periodic Snapshot Tasks). A daily schedule with 14-day retention is a sensible default. Snapshots are also the safe source for off-box rsync (see §10).

---

## 3. Set permissions (UI)

For each dataset, set ownership via the UI:

Datasets → select the dataset → **Permissions** card → **Edit**:

| Field | Value |
|---|---|
| Owner | `apps` (UID 568) |
| Owner group | `apps` (GID 568) |
| Apply Owner / Apply Group | both checked |
| Access Mode | `0700` for `postgres`; `0755` for `pdfs` |
| Apply permissions recursively | checked |

**Heads-up about the `postgres/` directory:** the `postgres:16-alpine` image runs its entrypoint as root, then automatically chowns the data dir to UID 70 (its built-in `postgres` user) before dropping privileges. After the first start, the directory will show owner `70:70`, not `apps:apps` — that's expected and correct. Leave it alone afterwards. The 568 you set in the UI is just so the host filesystem has a sensible default before Postgres takes over.

`pdfs/` stays `apps:apps` (568) — the API container runs as root inside the container and can write regardless.

---

## 4. Generate secrets

Two values you'll paste into the Custom App YAML:

```bash
# Postgres password (any strong string)
openssl rand -base64 24

# SESSION_SECRET — signs session cookies
openssl rand -hex 32

# DATA_ENCRYPTION_KEY — derives the AES-GCM data-at-rest key
openssl rand -hex 32
```

Save all three somewhere safe (password manager). Rotating `SESSION_SECRET` forces every user to log in again; rotating `DATA_ENCRYPTION_KEY` would invalidate any data encrypted with it (none yet — `services/crypto.py` has no callers).

---

## 5. Install the Custom App

Apps → **Discover Apps** → **Custom App** → **"Install via YAML"** (or **Custom App → YAML**, depending on TrueNAS UI version).

| Field | Value |
|---|---|
| Application Name | `job-applier` |
| YAML | paste the contents of `deploy/truenas/truenas-app.yaml` |

Before clicking Install, edit the YAML in the textarea to substitute the placeholders:

- `CHANGE_ME_strong_random` → the Postgres password from step 4 (appears in **3 places** — `db.environment`, `migrate.environment.DB_URL`, `api.environment.DB_URL`). All three must match.
- `CHANGE_ME_32_byte_hex` → the SESSION_SECRET and DATA_ENCRYPTION_KEY from step 4 (each appears in 2 places — `migrate` and `api`).
- `BASE_URL` → reverse-proxy URL (e.g. `https://jobs.yourdomain.tld`) or `http://<truenas-ip>:<port>` for LAN access.
- Image references default to `ghcr.io/wealthyparrot/job-applier-{api,web}:latest`. Pin a release by replacing `:latest` with `:vX.Y.Z`. Change the owner if you forked the repo.

### Map the volumes via the UI

In the Custom App install screen, scroll to the **Storage** section. For each volume the YAML declares, override the host path to the dataset you actually created:

| Container path | Map to |
|---|---|
| `/var/lib/postgresql/data` | `/mnt/tank/apps/job-applier/postgres` |
| `/data/pdfs` | `/mnt/tank/apps/job-applier/pdfs` |

### Choose the web port

Default host port is `8080`. To change it, set an environment variable in the Custom App's **Environment** section:

| Name | Value |
|---|---|
| `WEB_PORT` | `8090` (or whatever you prefer) |

The YAML uses `${WEB_PORT:-8080}:80`, so leaving it unset gives you 8080.

Click **Install**. TrueNAS pulls `postgres:16-alpine` and the two `ghcr.io/wealthyparrot/job-applier-*` images, runs `migrate` once, then starts the rest.

---

## 6. Verify

In Apps → `job-applier` → look at the containers tab. You should see:

| Container | State |
|---|---|
| `db` | running (healthy after ~10s) |
| `migrate` | exited 0 (one-shot, expected) |
| `api` | running |
| `web` | running |

From the TrueNAS shell (replace `8080` with your `WEB_PORT` if you changed it):

```bash
curl -s http://localhost:8080/api/health
# expect: {"status":"ok","db":"ok"}
```

If `api` is restarting, click into it → Logs. Most common cause: password mismatch between `db` and `api`/`migrate` env vars.

---

## 7. Expose the app

LAN-only is the simplest path: reach `http://<truenas-ip>:<WEB_PORT>` from inside your network.

For external access, put your own reverse proxy (nginx / Traefik / Caddy) in front of the web port, with HTTPS and an auth layer (Authelia, Authentik, oauth2-proxy, Cloudflare Access). Upstream is `127.0.0.1:<WEB_PORT>` if the proxy runs on the same TrueNAS box, or the box's LAN IP otherwise.

**Do not** forward the web port through your router to the internet without an auth layer in front.

---

## 8. First-run flow

Open the app URL in your browser:

1. **Create new profile** — name, avatar, paste your Anthropic API key (`sk-ant-...`).
2. *(Optional)* paste your existing CV — the wizard splits it into 3 master variants. ~30s.
3. Edit the Strategy library: master CVs / achievements / positioning / prompt templates.
4. **Board** → **+ Add job** → paste a job ad text. Source URL is optional. ~10s for normalization.
5. Open the card → **Assess** → ~30s → match/gap views populate.
6. **Tailor CV** → choose variant + template → render PDF → preview + download.
7. **Interview prep** → generate.

---

## 9. Backups (ZFS snapshots + rsync)

There is no in-app backup container. Use TrueNAS's native facilities:

1. **Periodic Snapshot Tasks** on `tank/apps/job-applier/postgres` and `tank/apps/job-applier/pdfs` (set up in §2). Snapshots are atomic and crash-consistent — safe to take while Postgres is running.
2. **Rsync Tasks** (Data Protection → Rsync Tasks) to push to an off-box target. Source the rsync from a snapshot path, not the live dataset, so the copy is consistent:
   - Snapshot path looks like `/mnt/tank/apps/job-applier/postgres/.zfs/snapshot/<snapshot-name>/`
   - Or use **Replication Tasks** (ZFS send/receive) if the destination is another TrueNAS or a host with ZFS — that's strictly better than rsync for ZFS-to-ZFS.

### Restore from a snapshot

In-place rollback: Datasets → select dataset → Snapshots → choose one → **Rollback**. Stop the app first.

File-level: copy from `/.zfs/snapshot/<name>/` back into the live dataset, again with the app stopped.

---

## 10. Updates

GitHub Actions builds and pushes new images to GHCR on every push to `main` (tagged `:latest`) and on `vX.Y.Z` tags (tagged with the semver).

To upgrade in place:

- **Tracking `:latest`** — Apps → `job-applier` → **Stop**, then **Start**. TrueNAS re-pulls and runs `migrate` first; if migration fails, `api` won't start (check `migrate` logs).
- **Pinning a version** — Apps → `job-applier` → **Edit** → bump the image tags in the YAML (e.g. `:v0.2.0` → `:v0.3.0`) → Save → Restart.

If a major schema change is landing and you want a safety net, take a manual ZFS snapshot of the postgres dataset before restarting.

---

## 11. Troubleshooting

### `api` container restarting in a loop

Almost always: password mismatch between `db` and the other services. Stop the app, edit the YAML in the UI (Apps → job-applier → Edit), make sure the Postgres password is identical in all three `environment:` blocks, save, restart.

### Postgres won't start: "could not write lock file" / permission denied

The `postgres/` directory was created with the wrong owner *and* something is preventing the entrypoint's chown. Stop the app, then:

```bash
chown -R 70:70 /mnt/tank/apps/job-applier/postgres
chmod 700 /mnt/tank/apps/job-applier/postgres
```

Restart the app.

### "Profile has no API key" when running assessment

Profile was created without pasting `sk-ant-...`. There is no in-app key edit yet — recreate the profile (data isolation per profile, so other profiles are unaffected; the empty one is just dropped).

### PDFs don't render (WeasyPrint font errors)

The api image installs `fonts-inter`, `fonts-source-sans-3`, `fonts-source-serif-pro`. If those packages drift on Debian and the `docker build` failed at apt-install, the image won't have built. Edit `backend/Dockerfile` to substitute available font names, or remove the font lines (CV will render with default fonts).

### Web port already in use

Set `WEB_PORT` in the Custom App's Environment section (e.g. `8090`) and restart.

### Resetting everything

In the UI: Apps → job-applier → **Delete**. Confirm. Then on the host:

```bash
rm -rf /mnt/tank/apps/job-applier/postgres/*
rm -rf /mnt/tank/apps/job-applier/pdfs/*
```

Reinstall via the YAML.

---

## 12. Resource sizing

| Resource | Steady state |
|---|---|
| RAM | ~350 MB (Postgres ~150, API ~150, web ~30) |
| CPU | Idle. LLM calls are network-bound. |
| Disk | <100 MB DB after 100 jobs; PDFs ~200 KB each |

You don't need CPU/memory limits.

---

## 13. SSH-only alternative

If you'd rather skip the Apps UI entirely and run pure docker-compose, see the README quickstart and the `docker-compose.yml` + `deploy/truenas/docker-compose.truenas.yml` files. The YAML method in this guide is just a UI-friendly wrapper around the same containers.

---

## 14. What I deliberately left out

- **HTTPS termination inside the stack** — your reverse proxy handles this; bundling certbot would be redundant.
- **Built-in auth** — out of scope for v1. Use the reverse-proxy auth layer.
- **In-app backup container** — TrueNAS ZFS snapshots + rsync/replication tasks are strictly better than a hand-rolled `pg_dump` cron.
