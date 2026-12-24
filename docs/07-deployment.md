# Deployment

> **Historical context.** Until January 2027 Clarumen also ran as a hosted
> service on Render and Cloudflare Pages, with AWS SES for mail and AWS Bedrock,
> later OpenRouter EU, for the LLM. That setup is retired. Clarumen is now
> self-hosted only. The sections below are kept as a record of how the hosted
> service ran, not as current instructions.

For a current install, use [32-self-hosting.md](32-self-hosting.md). The TrueNAS app
file is `deploy/truenas/clarumen-app.yaml`; images are published to GHCR by
`.github/workflows/build-images.yml`.

## ▶ Production topology — where everything lives and what deploys it

| Piece | Where | Deployed by |
|---|---|---|
| **Frontend (SPA)** | Cloudflare **Pages**, project `clarumen` → `https://clarumen.com` | Push to **`main`** → Pages builds `frontend/` (`npm run build` → `dist`) |
| **API** | Render web service `clarumen-api` → `https://api.clarumen.com` | Push to **`main`** → Docker build from `backend/Dockerfile` |
| **Worker** | Render background worker `clarumen-worker` (`python -m app.worker`) | Push to **`main`** |
| **Cron** | Render cron `clarumen-cron` (`python -m app.cron`, 03:00 UTC) | Push to **`main`** |
| **Database** | Render Postgres `clarumen-db` (Frankfurt, PG16) | `preDeployCommand: alembic upgrade head` on every API deploy |
| **Artefacts** (CV/cover-letter PDF+DOCX) | Cloudflare **R2** bucket `clarumen-artifacts` (EU) | Written at runtime, key `{account_id}/{filename}` |
| **LLM** | **OpenRouter** EU endpoint `eu.openrouter.ai` (Claude Haiku 5.5 / Sonnet 5.5, ZDR only); rollback: AWS Bedrock `eu-central-1` | Runtime; `LLM_PROVIDER=openrouter` (since 2026-12-07) |
| **Email** | **Amazon SES** (`eu-central-1`), sender `noreply@clarumen.com`, MAIL FROM `mail.clarumen.com` | Runtime |
| **DNS** | Cloudflare zone `clarumen.com` (business account) | Manual |

### Dependencies come from `uv.lock`, not a fresh resolve

`backend/Dockerfile` installs by exporting `uv.lock` to a hash-pinned requirements file and
running `pip install --require-hashes --no-deps`; the project itself installs `--no-deps` on
top. **CI does the same** (`uv sync --frozen --extra dev` in both backend jobs), so the image,
CI and a contributor following `CONTRIBUTING.md` all run identical versions.

This replaced `pip install -e .`, which re-resolved from PyPI on **every** build against the
floor-only ranges in `pyproject.toml`. That cost two incidents on 2026-08-21: a
documentation-only commit pulled `anthropic` 0.122 → 1.0.0 (a major bump, admitted by
`>=0.40`) and took every LLM call down; later the same day a green local suite failed in CI
because the two resolved independently. See the 2026-08-21 ADR.

- **uv is pinned at `0.12.5`** in both `backend/Dockerfile` and `.github/workflows/ci.yml`.
  Bump them together.
- `pyproject.toml`'s ranges are **compatibility floors only**. Editing one changes nothing on
  its own — run `uv lock` and commit the result.
- To take a deliberate upgrade: `uv lock --upgrade` (or `--upgrade-package <name>`), run the
  suite, commit the lock. That is now the *only* way versions move, which is the point.

### Build filters — docs commits should not redeploy

> **A note on how this nearly didn't work.** The `buildFilter` sat committed and inert for
> hours. The Blueprint was still tracking the **`feat/cloud-migration`** branch — the one named
> in this file's own usage comment — which stopped receiving commits at the 2026-08-20 cutover.
> **Every `render.yaml` change since then had been silently ignored**, including
> `LOG_FORMAT=json`. Repointing the Blueprint at `main` and resyncing applied both at once
> (2026-08-21). If a `render.yaml` change ever appears not to take, check the Blueprint's branch
> first — the services keep deploying from `main` regardless, so nothing looks broken.

The three Render services carry a `buildFilter` ignoring `docs/**` (added 2026-08-21). Before
it, a markdown-only commit rebuilt all three Docker images plus the SPA — four builds for a
change that shipped no code.

- **`render.yaml` is deliberately not ignored.** A blueprint change (an env var, a plan, the
  filter itself) must always be able to deploy, or config edits would silently never apply.
- Scoped to `docs/**` rather than `**/*.md`, so `README.md` / `CLAUDE.md` / `CONTRIBUTING.md`
  still deploy. Wasteful but safe, and they change rarely.
- **Cloudflare Pages is not covered** — it has its own build configuration, so docs commits
  still rebuild the SPA. Worth doing there too if it ever becomes annoying.
- Build filters affect **autodeploys only**. A manual deploy from the dashboard always runs.

> ⚠ **One semantic is unverified** (and moot until the filter is actually synced, above).
> Render's docs state that ignoring takes precedence over
> including, but do not spell out what happens when a *single commit* touches both an ignored
> and a non-ignored file (e.g. `docs/07-deployment.md` **and** `backend/app/main.py`). The
> near-certain behaviour — and the only sane product design — is that any non-ignored change
> triggers a deploy. It has not been proven here.
>
> **Confirm it the first time a mixed commit lands**: push it, then check that a deploy was
> created (`mcp__render__list_deploys`, or the dashboard). If none appears, the semantics are
> the dangerous ones and this filter must be removed immediately — a code change that silently
> does not deploy is far worse than a wasted build. The repo's small-focused-commit convention
> makes mixed commits rare, which limits the exposure but does not remove it.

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
| `mail` MX + TXT, three `*._domainkey` CNAMEs | Amazon SES (`eu-central-1`) | DNS-only | Magic-link email; breaking these kills login. The MX is SES's bounce handler (`feedback-smtp.eu-central-1.amazonses.com`), the TXT its SPF, the CNAMEs Easy DKIM. |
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

## LLM residency — current: OpenRouter EU (since 2026-12-07)

**What runs.** `LLM_PROVIDER=openrouter`, base URL `https://eu.openrouter.ai/api` (any other host is refused in code), key `OPENROUTER_LLM_API_KEY` (`clarumen-prod-2`, [amount]/month limit). The account routes only to zero-data-retention endpoints; endpoints that train on data are off. Observed routing: Sonnet 5.5 → Amazon Bedrock EU, Haiku 5.5 → Google Vertex EU; both are on OpenRouter's ZDR endpoint list.

**The precise claim.** Prompts, completions and inference stay in Europe (EU/EEA, UK, Switzerland); a request with no eligible European endpoint fails rather than leaving the region. OpenRouter's account, billing, security-log and request metadata (time, model, tokens, cost) may be stored in the US. We send no user, session or account identifiers. OpenRouter, Inc. (New York) is the processor; Bedrock and Vertex are its sub-processors. Sources, DPA terms and open items: `docs/18-dpia-draft.md` §Sharing.

**Why the August verdict below changed.** It rejected OpenRouter because its DPA looked enterprise-gated and it seemed to act as a controller with its own analytics. By December 2026: the DPA is incorporated into the Terms for commercial use (SCCs, Irish law), the EU endpoint keeps inference in-region, prompt logging is opt-in and skipped on the EU domain, and ZDR is enforceable account-wide. Choice and model-lab evidence: `docs/13-decisions.md` (2026-12-06/07).

**Rollback.** Set `LLM_PROVIDER` back to `bedrock` in `render.yaml` and merge. The Bedrock map serves the 5.5 names as Sonnet 4.6 / Haiku 4.5. The AWS keys stay until Bedrock is decommissioned (`docs/cloud-migration-status.md`).

## LLM residency — history: why Bedrock EU (2026-08-20 → 2026-12-07)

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

The backend image needs `pandoc` installed (run as a sandboxed subprocess by `services/pdf.py` for the markdown→DOCX export of tailored CVs and cover letters). On Debian/Ubuntu base images: `apt-get install -y pandoc`. The package is ~50MB. Without it, the `/jobs/{id}/cv/render` and `/jobs/{id}/cover-letter/render` endpoints return 500 with a clear "is pandoc installed on the server?" message — the rest of the app keeps working. WeasyPrint stays in use for PDF rendering.

## Local development

> **Self-hosting (2026-12-16):** `docker-compose.yml` and `.env.example` now target a self-hosted
> install (password sign-in, local storage, no email service). Follow `docs/32-self-hosting.md`;
> the same steps give a local development stack.

```bash
git clone https://github.com/wealthyparrot/clarumen.git
cd clarumen
cp .env.example .env
# Edit .env — at minimum set:
#   SESSION_SECRET=$(openssl rand -hex 32)
#   DATA_ENCRYPTION_KEY=$(openssl rand -hex 32)
#   BASE_URL=http://localhost:8080
# Mail is optional locally: with no provider credentials the magic link is
# written to the API log instead of sent, which is usually what you want.
# To send for real, set MAIL_PROVIDER=ses plus SES_ACCESS_KEY_ID /
# SES_SECRET_ACCESS_KEY.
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

## Generic NAS / Docker host — ⛔ HISTORICAL

> **⛔ NOT production. The NAS was stopped 2026-08-19 and must not be restarted** — any write
> there diverges from the Render database and is silently lost.
>
> This banner was wrong twice until 2026-08-22. It said the NAS *"remains the live production
> path until then"* — the cutover happened on 2026-08-19/20, so that had been false for three
> days — and it pointed at `docs/11-cloud-architecture.md` as the replacement, which is itself
> ⛔ historical (it describes a Vercel/Fly/Supabase target that was never built). A superseded
> document naming another superseded document as the current answer.
>
> - **Current production topology:** the *"Production topology"* section at the top of this file
> - **Migration record + what is still open:** [`cloud-migration-status.md`](./cloud-migration-status.md)
>
> Kept for local development with `docker compose`, and as the record of what ran until the
> cutover. Restore point: tag `nas-stable` (`afb520b`).

Use `deploy/truenas/docker-compose.nas.yml`. Set `DATA_ROOT` to the path where datasets are mounted:

```bash
DATA_ROOT=/path/to/data \
  docker compose -f deploy/truenas/docker-compose.nas.yml up -d
```

Or add `DATA_ROOT` to your `.env` file.

## TrueNAS Scale 24.10 — ⛔ HISTORICAL

> **⛔ Setup instructions for a decommissioned platform.** Repeated here because this is a
> sibling heading: a reader arriving from the table of contents or a search hit never passes
> the banner on the section above. Production runs on Render — see *"Production topology"* at
> the top of this file.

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

> **⛔ This section described the NAS until 2026-08-22** — ZFS snapshots, a USB-attached disk,
> and an `rclone` push to Backblaze B2 driven by `BACKUP_RCLONE_REMOTE`. **None of that exists.**
> The NAS was stopped on 2026-08-19 and none of those mechanisms were ever rebuilt on Render.
> It also named a `clarumen-backups` B2 bucket, which now collides with the real R2 bucket
> while describing a completely different mechanism — the most confusing kind of stale doc.
>
> Replaced with what actually runs. **Full design, retention schedule, Art. 17 position and
> restore runbook: [`20-backup-and-restore.md`](./20-backup-and-restore.md).**

### What runs today

| Layer | Mechanism | Window |
|---|---|---|
| **Point-in-time recovery** | Render, automatic on `clarumen-db` | **3 days** (Hobby workspace; Pro+ is 7) |
| **Manual logical export** | Render dashboard → Recovery → Create export (`.dir.tar.gz`) | Render keeps **7 days** |
| **Off-platform backup** | `clarumen-cron` daily 03:00 UTC → encrypted `pg_dump` → Cloudflare **R2 `clarumen-backups`** (EU) | **7 days**, R2 lifecycle rule |

The third row is the one that survives losing Render. The first two do not — PITR lives inside
the platform it protects against, and a dashboard export that is never downloaded is not
off-platform.

**Artefacts (CVs, PDFs) are NOT backed up, deliberately.** They live in R2 `clarumen-artifacts`
and are regenerable from the markdown held in Postgres at no LLM cost — the same reasoning that
let the 2026-08-19 migration null 31 artefact paths instead of copying the files.

### Why the design looks the way it does

Three constraints that are not obvious and are easy to undo:

1. **Separate bucket, separate token.** The `BACKUP_*` credentials live on `clarumen-cron`
   ALONE, never in the shared `clarumen-config` group. A backup the app's own credentials can
   delete defends against Render failing but not against anything that reaches the app.
2. **R2 has no write-only permission.** The narrowest grant, `Object Read & Write`, includes
   delete — so the token *can* erase what it writes, and only the **bucket lock** stops it.
   Verified 2026-08-22: the token's delete is refused, and it cannot reach
   `clarumen-artifacts`. This is also why backups cannot share the artefacts bucket — that one
   must stay deletable for Art. 17 erasure, so it cannot be locked.
3. **Lock duration must equal retention (7 days). Never "indefinitely".** Lock rules take
   precedence over lifecycle rules, so a longer lock silently prevents the prune and
   permanently breaks the bounded-retention commitment the Art. 17 position rests on.

### Is it working?

`/admin/health` → **Off-platform backup** reports the age and size of the last *successful*
run, read from `backup_runs` (migration `0194`). Not a configuration flag — the credentials are
scoped to the cron and the health endpoint runs on the API, so configuration is invisible
across that boundary. Age also catches the failure configuration never can: a backup that was
set up correctly and then silently stopped.

A failed run emails `FOUNDER_EMAIL` and is recorded before the email is attempted, so a mail
outage cannot also lose the evidence.

### Restore

Full runbook in [`20-backup-and-restore.md`](./20-backup-and-restore.md) §7. Short form:

```bash
# decrypt with the ESCROWED passphrase (password manager — not the Render copy)
openssl enc -d -aes-256-cbc -pbkdf2 -in <file>.dump.enc -out restore.dump \
  -pass env:BACKUP_ENCRYPTION_KEY
pg_restore --list restore.dump | head          # sanity-check BEFORE touching anything live
pg_restore -d "$SCRATCH_DB_URL" --no-owner --no-privileges restore.dump
```

⚠ Render's **dashboard export** is *directory* format and is **not** interchangeable with
these `-Fc` files: `tar -xzf` then `pg_restore -d <url> <dir>`.

⚠ **The restore drill has NOT been run.** Decrypt + `PGDMP` header was verified 2026-08-22;
a full `pg_restore` into a scratch database was not. RTO/RPO in `docs/20` §7 are estimates.

## Observability

### Alerting inventory — what tells you what

*Consolidated 2026-08-22, after closing all four of the "detection exists, notification
does not" gaps. The column that matters is the last one: an alert that runs on the platform it
watches cannot report that platform being down.*

| Failure | Detected by | Notifies | Off-platform? |
|---|---|---|---|
| **Postgres unreachable** | `GET /api/health/ready` (503) | **Uptime Kuma on the NAS**, 60s poll | ✅ yes — this is why it lives there |
| API process down | Render `healthCheckPath` → restart + "unhealthy service" | Render email/Slack | ❌ no |
| Build or deploy failed | Render | Render email/Slack | ❌ no |
| **Deploy never went live** | `verify-deploy` workflow polls `/api/version` | GitHub (a red run on `main`) | ✅ yes — GitHub |
| **Nightly backup failed** | `app/cron.py::run_backup_step` | Founder email **and** Render cron-failure notification | ⚠️ mixed — the email leaves the platform, the detection does not |
| **Backup silently stopped** | `services/backup_monitor.py` in the **worker**, 6h checks / 48h threshold | Founder email, 1/day max | ❌ no — see note |
| Free account at daily AI limit | `services/ops_snapshot.py` (`free_at_daily_limit_24h`) | Health row + nightly digest; replaced the spend-anomaly detector 2026-12-07 | ❌ no |
| **Nightly summary** (spend vs caps, LLM success rate, queue, backup age, flags, each cron step's result) | `services/ops_digest.py`, last step of `app/cron.py` (since 2026-12-07) | One founder email a night; subject says "all clear" or "N things to check". `OPS_DIGEST_ENABLED=false` turns it off | ❌ no — a cron that never runs sends no digest, so a missing email is itself the signal |
| **Application errors** | Sentry (EU) — API, worker **and** cron, via `app/observability.py` | Sentry, per its alert rules ⚠️ | ✅ yes — Sentry is off-Render |

**⚠️ Caveat on the Sentry row.** The DSN is set and events are confirmed reaching EU ingest,
so exceptions are now captured from all three processes. Whether anyone is *told* depends on
Sentry's own alert rules, which are project configuration, not code — provisioning the project
does not create them. Until those rules are set, errors are recorded and searchable but do not
page. That is a smaller gap than "invisible", and a different one.

**On the backup staleness row.** It runs in the worker because **the cron cannot check
itself** — a job that stops being invoked never fails, so it is never running to notice. That
places it in-platform: if Render is down the worker is down and it stays silent, which is why
the Kuma row above it exists. The two are complementary, not redundant: Kuma sees "the platform
is down", this sees "the platform is fine and a job stopped".

**Why `healthCheckPath` stays on liveness.** Render restarts an instance after 60s of failed
health checks. Pointing it at `/api/health/ready` would make a *database* outage trigger an
*API* restart loop plus alerts blaming the wrong component. Liveness must stay dumb; readiness
is what the external monitor watches.


### Structured logging (Bucket A A13)

The API emits structured JSON logs via `structlog` (see `backend/app/main.py::_configure_structlog`). Each request gets a `request_id` (uuid4 prefix) and a resolved `account_id` (if the session cookie decodes) bound into the structlog context, so every log line emitted during the request carries both fields. The middleware also adds `path` and `method`.

Set `LOG_FORMAT=json` in production. **Currently unset on Render** — the `clarumen-config` env group in `render.yaml` omits it, so production emits human-readable `ConsoleRenderer` output rather than JSON. Add it to the env group when log ingestion is wired up. Local dev defaults to `structlog.dev.ConsoleRenderer` (human-readable key=value). `LOG_LEVEL` defaults to `INFO`; set to `DEBUG` for verbose tracing.

Existing `logging.getLogger(__name__)` callers across the codebase automatically render through the structlog pipeline via the stdlib bridge — no per-module rewrites needed. The X-Request-ID header is echoed back on every response for client-side correlation.

### Uptime monitor (Bucket A A14)

#### Three probes, and why liveness and readiness must stay separate

| Path | Purpose | Touches Postgres? |
|---|---|---|
| `/api/health` | **Liveness.** Render's `healthCheckPath`. | No — by design |
| `/api/health/ready` | **Readiness.** What external monitors watch. | Yes, memoised 10s |
| `/api/version` | **Which build is live.** Answers "did my commit ship?" | No |

`/api/health` returns `{"status":"ok"}` and never queries the database. It is unauthenticated and edge-reachable, so a `SELECT 1` there would be a free way for anyone to make the API hit Postgres on every request.

> ⚠ **Never add a database check to `/api/health`.** Per [Render's health-check docs](https://render.com/docs/health-checks), 15s of consecutive failures stops traffic to the instance and **60s restarts it**, with a notification. Restarting the API does not fix Postgres — so a database outage would become a database outage *plus* an API restart loop *plus* alerts blaming the wrong component. `tests/api/test_health_ready.py` guards both halves of this: liveness must not query, and `healthCheckPath` must stay on `/api/health`.

`/api/health/ready` runs the `SELECT 1` and returns `200 {"status":"ok","db":"ok"}` or `503 {"status":"degraded","db":"down"}`. A third case, `503 {"status":"stale"}`, means the probe has been stuck longer than 60s — see below. The result is cached for 10s, which is the whole abuse defence: a 60s monitor gets a fresh probe every time, while a flood costs Postgres at most one query per 10s per process. (It is deliberately *not* protected by `services/rate_limit.py` — that limiter is Postgres-backed, so it would hit the database to decide whether to check the database.)

#### `/api/version` — did the deploy actually happen?

```
$ curl -s https://api.clarumen.com/api/version
{"commit":"f337581ae73c","branch":"main","service":"clarumen-api"}
```

Unauthenticated, no database, three environment variables Render injects at build
time. Absent values read `"unknown"` rather than disappearing, so the key set is
stable across environments.

This closes a gap the readiness probe structurally cannot: **a failed Render build
is invisible over HTTP.** Render keeps serving the previous image, so the app stays
green while your commit never shipped — "the deploy broke production" and "the
deploy did not happen" looked identical from outside. Before this endpoint the only
way to tell them apart was the Render API or dashboard.

`branch` earns its place from a real incident: on 2026-08-20/21 every `render.yaml`
edit was silently inert for a day because the Blueprint still tracked
`feat/cloud-migration` while the services deployed from `main` independently.
Nothing looked wrong. A deploy that reports the branch it came from turns that from
archaeology into a `curl`.

**Public deliberately.** The repo is private, so the SHA resolves to nothing for an
outsider, and gating it behind auth would defeat the purpose — the value is checking
a deploy from anywhere, including a credential-less uptime monitor. Revisit if the
repo is ever made public.

After any deploy worth confirming:

```
curl -s https://api.clarumen.com/api/version | jq -r .commit   # vs `git rev-parse --short=12 HEAD`
```

The cache also carries a **staleness ceiling** (60s, 6× the TTL), which matters more than the TTL. If the probe *hangs* rather than failing — a black-holed DB host — the thread holding the probe lock never releases it, and "serve the last known answer" silently becomes "serve last week's answer" with a `200`. Since the monitor below checks the status code only, that would render a total outage as green: the one request that triggered the hang times out and reports down, then the 30s retry gets an instant cached "ok" and the outage reads as a blip. Past the ceiling the endpoint answers `503 {"status":"stale"}` instead. Guarded by `test_readiness_stops_trusting_a_cache_older_than_the_ceiling`.

#### What is already covered, and what these monitors add

| Failure | Detected today | By what |
|---|---|---|
| API process down / wedged | ✅ | Render health check → restart + "unhealthy service" notification |
| **Postgres down** | ❌ | `/api/health` answers 200 throughout; Render stays silent |
| Cloudflare Pages down | ❌ | Render has no visibility into Pages |

> **Do this first — it may be one toggle.** Render's notifications (email / Slack / webhook) cover build and deploy failures, failed cron jobs, and unhealthy services. Confirm they are enabled at **Failure** level for the workspace or for `clarumen-api`, and routed somewhere that reaches you out of hours. Without that, the alerting Render already performs goes nowhere. Render shows Postgres metrics (disk, connections, operations) but has **no native alerting on them** — the documented route to that is the [Datadog integration](https://render.com/docs/datadog), which runs an agent per instance. Not worth it for one signal an outside-in HTTP check gets for free, and an external monitor also sees edge and DNS failures an in-platform agent cannot.

#### Uptime Kuma setup

Three monitors:

| Monitor | URL | Catches |
|---|---|---|
| **API + DB** | `https://api.clarumen.com/api/health/ready` | Render service, edge, **and Postgres** |
| API liveness | `https://api.clarumen.com/api/health` | API process down while the DB is fine — distinguishes the two |
| SPA | `https://clarumen.com` | Cloudflare Pages failure, independent of the API |

Settings for the **API + DB** monitor:

| Field | Value | Why |
|---|---|---|
| Monitor Type | `HTTP(s)` | **Plain, not `HTTP(s) - Keyword`** — see below |
| URL | `https://api.clarumen.com/api/health/ready` | |
| Heartbeat Interval | `60` seconds | Longer than the endpoint's 10s cache, so every check is a fresh probe |
| Retries | `2` | |
| Retry Interval | `30` seconds | Rides out a redeploy or a single blip without paging — Render redeploys outlast one interval |
| Request Timeout | `10` seconds | |
| Accepted Status Codes | `200-299` | Kuma's default. This **is** the database check: the endpoint returns `503` when Postgres is unreachable. |
| Ignore TLS/SSL error | off | |
| Notification | any channel that actually reaches you | An unrouted monitor is the same as no monitor |

All three monitors are plain `HTTP(s)` with the same interval and retry settings.

> **Do not add a keyword check.** It was tried on 2026-08-21 and produced a false DOWN for
> eight minutes against a perfectly healthy API. Two reasons not to repeat it:
>
> 1. **It is redundant.** `api/health.py::_ready_payload` sets the status code and the body in
>    one place, together — a `200` carrying `db:"down"` is unreachable. The status code already
>    carries the whole signal, and the code/body agreement is test-guarded by
>    `tests/api/test_health_ready.py::test_readiness_503_when_db_down`. A keyword adds no
>    coverage the accepted-status-code range does not already give you.
> 2. **It is fragile in a way that fails silently-wrong.** The keyword `"db":"ok"` copied out of
>    rendered documentation carries typographic quotes (`"` U+201C / `"` U+201D) rather than
>    ASCII `"`. They are visually identical in the Kuma form and never match, so the monitor
>    reports:
>
>    ```
>    200 - OK, but keyword is not in [{"status":"ok","db":"ok","age_s":0}]
>    ```
>
>    A red monitor pointed at a healthy service is worse than no monitor — it is exactly how an
>    on-call habit of ignoring the dashboard gets trained.
>
> If you ever do need a keyword for a different endpoint, **type it by hand** rather than
> pasting it, and prefer one with no quote characters.

⚠ Note the API host: `BASE_URL` is the **SPA** origin (`clarumen.com`), which serves no `/api` route. Pointing a monitor at `BASE_URL/api/health` silently probes the SPA's catch-all and reports green regardless of API state.

#### Where Uptime Kuma runs

**On the NAS** (decided 2026-08-21). The monitor must live **off-platform** — anything hosted on Render cannot report Render being down.

Running Uptime Kuma there does **not** violate the "NAS app containers are stopped and must not be restarted" rule in `CLAUDE.md`. That rule exists because *clarumen app* writes would diverge from the cloud database; Uptime Kuma touches neither the app nor the database. Only the clarumen containers stay down.

> ⚠ **This gives the NAS a live production role.** C6 NAS teardown (`09-roadmap.md` §3) now has a prerequisite: relocate or replace the monitor first, or tearing the NAS down silently removes the only thing watching production.

### pg_stat_statements (Bucket A A16)

Migration `0094_pg_stat_statements` runs `CREATE EXTENSION IF NOT EXISTS pg_stat_statements`.

**On Render this needs no operator setup.** The managed Postgres image already preloads the library, so the extension is live and accumulating — verified against `clarumen-db` on 2026-08-21: **890 statements tracked, busiest at 474,600 calls**.

> ⚠ Migration `0094`'s docstring still describes a one-time operator prerequisite — edit `postgresql.conf`, set `shared_preload_libraries`, restart Postgres — and this section used to repeat it. That was the NAS/compose reality and is **superseded**: on Render it is neither necessary nor possible, since `postgresql.conf` is not operator-editable. The migration text is left alone because migrations are a historical record, not living documentation.

Checking it yourself: `SHOW shared_preload_libraries` returns NULL for the application role (the setting is superuser-visible only), so that is not a useful probe. Query the view instead — `SELECT count(*) FROM pg_stat_statements;` returning a non-zero count is the real confirmation.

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

**Edge.** Nothing is host-exposed: Render terminates TLS and fronts `clarumen-api`, Cloudflare Pages serves the SPA. The API sets its own security headers — HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and a `default-src 'none'; frame-ancestors 'none'` CSP — in `backend/app/main.py::security_headers_middleware`, because nginx is retired and Cloudflare is a pass-through in front of Render. API responses are data, not documents, so nothing should execute; the one endpoint with a same-origin iframe preview opts itself down to `SAMEORIGIN`.

**DNS.** `api.clarumen.com` is deliberately DNS-only (grey cloud): Render already fronts the service with its own Cloudflare, and proxying ours on top risks Error 1000. See the topology section above.

**Database.** `clarumen-db` accepts **no external connections** — `ipAllowList: []` in
`render.yaml` (2026-08-21). It had been `0.0.0.0/0` since creation: reachable from any address
on the internet, gated by credentials and TLS alone, while `01-architecture.md` claimed
"private, never exposed". It stayed open because the field was **omitted**, and Render's rule
for an existing database is *retain the current ranges* — omission means leave alone, not lock
down.

The application is unaffected and this was verified, not assumed: `DB_URL` and `DB_DIRECT_URL`
both resolve from `fromDatabase: property: connectionString`, which Render documents as the URL
"for connecting to the datastore over the private network". The allow list governs only the
*external* URL. Three consecutive `/api/health/ready` probes returned `db: "ok"` immediately
after the change, with no errors on api or worker.

> **Ad-hoc database access, no allow-list entry required.** Dashboard → `clarumen-api` →
> **Shell**. That session runs inside the container, which already holds the internal
> connection string, so it works regardless of the allow list — and needs no static IP:
>
> ```bash
> python -c "
> from app.db import SessionLocal
> from sqlalchemy import text
> s = SessionLocal()
> print(s.execute(text('SELECT count(*) FROM coach_memory_entries')).scalar())
> "
> ```
>
> There is no `psql` binary in the image — `backend/Dockerfile` installs `psycopg[binary]`, the
> Python driver, not `postgresql-client`.

> ⚠ **`mcp.render.com` can no longer query this database.** The Render MCP connects over the
> **external** endpoint (`…frankfurt-postgres.render.com`, confirmed from the connection error),
> so read-only MCP queries now fail. That is the correct outcome — it means those queries had
> been traversing a publicly-reachable endpoint — but it removes a diagnostic path. Use the
> shell above.

> ⚠ **To roll back, re-add the rule EXPLICITLY.** Deleting the `ipAllowList` lines does **not**
> restore access: an omitted field means "retain current", and current is empty. Use
> `- source: 0.0.0.0/0`. For an emergency stop the dashboard is instant, but `render.yaml` must
> follow or the next blueprint sync re-blocks it.

**Application.** Magic-link auth, with a signed cookie carrying an opaque session id resolved against `auth_sessions` — revocable server-side, 14-day idle timeout (see [`06-auth.md`](./06-auth.md)). Admin routes that can destroy data or edit the prompt templates every account's LLM calls execute additionally require a session created within the last hour (`deps.require_recent_admin`), so a stolen long-lived admin cookie is not enough.

**Secrets.** Every key marked `sync: false` in `render.yaml` lives only in the Render `clarumen-config` env group and never in git.
