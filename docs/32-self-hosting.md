# Self-hosting Clarumen

Clarumen runs on one machine with Docker Compose: a NAS, a home server or a small VPS. The only
paid service it needs is an LLM API key (Anthropic, or OpenRouter). Sign-in works with a password
and, optionally, Google; no email service is required.

## What runs

| Service | What it does |
|---|---|
| `db` | Postgres 16. Data in `$DATA_ROOT/postgres` (or `PG_DATA_DIR`) |
| `migrate` | Applies database migrations, then exits. Runs before the API starts |
| `api` | The FastAPI backend |
| `worker` | Runs job assessments from the queue |
| `cron` | Daily maintenance at 03:00 (container time): retention, coach memory, the nightly profile pass, and an off-site backup if configured |
| `web` | nginx: serves the app on port 80 (published as `WEB_PORT`) and proxies `/api` to the API. Port 8081 serves only the Claude connector endpoints |
| `cloudflared` | Optional (`--profile connector`): a Cloudflare Tunnel that exposes port 8081 only |

Needs about 3 GB of RAM in total and an x86-64 or arm64 machine that runs Docker.

## First install

```bash
git clone <this repo> clarumen && cd clarumen
cp .env.example .env && chmod 600 .env
# Fill in POSTGRES_PASSWORD, SESSION_SECRET, DATA_ENCRYPTION_KEY (openssl rand -hex 32 each),
# BASE_URL, CORS_ORIGINS and ANTHROPIC_API_KEY. Keep a copy of the secrets in a password
# manager (and of BACKUP_ENCRYPTION_KEY if you set one: off-site dumps need it to open).
docker compose up -d --build
docker compose run --rm api python -m app.cli create-admin you@example.com --name "Your Name"
docker compose run --rm api python -m app.cli single-user
```

Open `BASE_URL` and sign in with that email and password.

- `create-admin` makes (or promotes) an account with admin rights, full features, no billing and
  connector access, and asks for a password.
- `single-user` closes sign-ups (invites required, sign-up cap at the accounts that have signed in)
  and switches the Claude connector on for the install.
- More people: create them with `create-admin` (they become admins) or from Admin → Users, then
  `python -m app.cli set-password <email>`.

## HTTPS and your reverse proxy

The session cookie is marked secure when the request arrived over HTTPS, so put a TLS-terminating
proxy (Nginx Proxy Manager, Caddy, Traefik) in front of `WEB_PORT`, even on a home network:

- Forward to `http://<host>:<WEB_PORT>` and pass `X-Forwarded-Proto`.
- Set read and send timeouts to 300 seconds. Coach and tailoring calls can take minutes, and the
  common 60-second default cuts them off.
- A certificate for a private address: use a DNS challenge (for example Let's Encrypt with a
  Cloudflare API token), and a DNS record that points the name at the machine's private IP. The
  name then works the same at home and over a VPN.

Set `BASE_URL` and `CORS_ORIGINS` to that `https://` address.

## Sign in with Google (optional)

1. In Google Cloud console → APIs & Services → Credentials, create an OAuth client ID of type
   **Web application**.
2. Authorised redirect URI: `<BASE_URL>/api/auth/google/callback`.
3. Put the client ID and secret in `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` and restart
   (`docker compose up -d`).

Google only signs in an account that already exists here, matched by verified email the first
time and by Google's account id after that. It never creates accounts.

## Claude connector (optional)

Claude's connector calls Clarumen from Anthropic's servers, so its endpoints must be reachable from
the internet. The app itself does not have to be. The `web` container serves only these paths on
port 8081, and everything else there returns 404:

`/mcp`, `/.well-known/oauth-protected-resource[/mcp]`, `/.well-known/oauth-authorization-server`,
`/oauth/authorize`, `/oauth/register`, `/oauth/token`, `/oauth/revoke`.

With Cloudflare (free):

1. Zero Trust → Networks → Tunnels → create a tunnel; copy its token into
   `CLOUDFLARE_TUNNEL_TOKEN`.
2. Add a public hostname, for example `mcp-clarumen.example.com`, with service
   `http://web:8081`.
3. Set `API_BASE_URL=https://mcp-clarumen.example.com` and start with
   `docker compose --profile connector up -d`.
4. In Clarumen, Admin → Users, tick "MCP access" for your account (`create-admin` already does).
5. In Claude, add a custom connector with the URL `https://mcp-clarumen.example.com/mcp`.

When you connect, Claude opens the consent screen in your browser on `BASE_URL`, your private
address, so approve it from home or over your VPN. Consider a Cloudflare rate-limiting rule on
`/oauth/token`.

## LLM provider

`LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY` uses the Anthropic API directly; set a monthly
spend limit in the Anthropic console. `LLM_PROVIDER=openrouter` with `OPENROUTER_LLM_API_KEY` uses
OpenRouter's EU endpoint. Daily per-account and global spend caps are in Admin → Settings either
way.

## Backups

- `scripts/selfhost/backup.sh [dir]` writes a verified `pg_dump` and a tarball of generated files,
  keeping the newest 14. Run it nightly (cron, or your NAS scheduler) and copy the directory off
  the machine (rclone, ZFS replication, a USB disk).
- Optionally, set the five `BACKUP_*` variables and the daily job also uploads an encrypted dump
  to any S3-compatible bucket.
- Filesystem snapshots (ZFS) of `DATA_ROOT` are a good extra layer, not a replacement: a dump
  restores into any Postgres 16.

Restore: `scripts/selfhost/restore.sh <file.dump>` (asks before replacing the database).

## Updates

`scripts/selfhost/update.sh` backs up, checks out the newest release, rebuilds and restarts. It
stops without changing anything if your install already has commits that are not in a release;
`scripts/selfhost/update.sh main` follows unreleased work on `main` instead. The
`migrate` service applies new migrations before the API starts. Migrations are forward-only, so
the backup taken first is the way back.

## Moving from another Clarumen install

1. Take a `pg_dump -Fc` of the old database.
2. Generate fresh secrets for `.env`. As of 2026-12 no column is encrypted with
   `DATA_ENCRYPTION_KEY` (`services/crypto.py` has no callers yet), so the old install's key is
   not needed. If that changes, reuse the old key.
3. `docker compose up -d db`, then `scripts/selfhost/restore.sh old.dump`.
4. Copy the old install's generated files into `$DATA_ROOT/files` (from an S3/R2 bucket:
   `rclone copy remote:bucket $DATA_ROOT/files`; the key layout `{account_id}/{filename}` is the
   same).
5. `docker compose run --rm api python -m app.cli set-password you@example.com`, then
   `python -m app.cli single-user`.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Sign-in succeeds but you are sent back to the login page | Not on HTTPS while `BASE_URL` is `https://`, or the proxy does not pass `X-Forwarded-Proto` |
| Assessments stay "pending" | The `worker` service is not running: `docker compose ps`, `docker compose logs worker` |
| Coach replies cut off after a minute | Reverse-proxy timeouts below 300 s |
| Every AI call fails with 401 | Wrong or missing `ANTHROPIC_API_KEY` in `.env`; restart after changing it |
| Google says "redirect_uri_mismatch" | The redirect URI in Google Cloud must be exactly `<BASE_URL>/api/auth/google/callback` |
