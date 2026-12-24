from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    db_url: str
    # ── Database connection topology (A4, cloud migration) ──────────────────
    # `db_url` is the runtime URL the web + worker processes connect through.
    # On Render behind the transaction-mode connection pooler, set
    # `db_transaction_pooler=true`: SQLAlchemy then uses NullPool (the pooler
    # owns the pooling — a client-side QueuePool would stack a second layer)
    # and disables psycopg3 server-side prepared statements
    # (`prepare_threshold=None`), which a transaction pooler cannot carry across
    # checkouts. On the NAS / local / any direct connection, leave it false → a
    # bounded QueuePool, exactly as the pre-cloud deploy ran.
    db_transaction_pooler: bool = False
    # Direct (session-mode) URL for schema migrations. Alembic must NOT run
    # through a transaction pooler — DDL, advisory locks and multi-statement
    # transactions need a real session — so in prod point this at Render's
    # direct/internal connection string. Falls back to `db_url` when unset (NAS
    # / local, where `db_url` is already a direct connection).
    db_direct_url: str | None = None
    # QueuePool sizing for the direct-connection case (ignored under the
    # transaction pooler and SQLite). Connection budget ≈
    # (pool_size + max_overflow) × process count; keep web + worker within
    # Postgres `max_connections` (Render Starter PG ≈ 22, so 5+5 per process
    # leaves room for one web + one worker plus migrations/psql). Tunable
    # without a redeploy.
    db_pool_size: int = 5
    db_max_overflow: int = 5
    # Secret split (Bucket A A3, deployed with improvement-report P0-3/P1-2):
    # one secret, one job. SESSION_SECRET signs the session cookie;
    # DATA_ENCRYPTION_KEY derives the AES-GCM data-at-rest key. Both are
    # required so a missing var fails loud at boot instead of silently
    # falling back to a shared secret. APP_SECRET is gone: its only two
    # consumers were the fallback paths in services/session.py and
    # services/crypto.py, and the on-disk value was treated as burned
    # (docs/14-improvement-report.md P0-3).
    session_secret: str
    data_encryption_key: str
    # Session-cookie Domain attribute. None (default) = host-only cookie,
    # correct for local dev / the single-host NAS. Set to ".clarumen.com" at
    # the Cloudflare Pages + Render cutover so the apex frontend
    # (clarumen.com) and the api subdomain (api.clarumen.com) share the
    # session — same registrable domain, so SameSite=lax cookies ride the
    # cross-subdomain fetch (improvement-report P2; the split fails auth
    # without it). Threaded into every set_cookie AND delete_cookie — a
    # delete with a mismatched Domain silently no-ops.
    cookie_domain: str | None = None
    # Public base URL of the app. Local default; set BASE_URL=https://clarumen.com
    # on Render. Used to build absolute links (magic-link emails, etc.).
    base_url: str = "http://localhost:8080"
    # Public base URL of the API itself (OAuth issuer and the /mcp resource).
    # Set API_BASE_URL=https://api.clarumen.com on Render. Empty = derive it
    # from the request, which is fine locally and in tests.
    api_base_url: str = ""
    # Envelope-from for outbound mail. Must be an SES-verified identity or
    # sending fails. Default targets the cloud domain; override via MAIL_FROM
    # if a different verified sender is needed. Was hardcoded to
    # noreply@example.com (the old NAS sender), then Resend-verified until
    # 2026-09-26.
    mail_from: str = "Clarumen <noreply@clarumen.com>"

    # ── Sign-in methods (self-hosting, 2026-12-16) ──────────────────────────
    # A self-hosted install should not need a paid email service to sign in.
    # Password and Google sign-in only ever sign in an EXISTING account (made
    # by `python -m app.cli create-admin` or an admin); they never create one.
    # Magic links stay the default, so the hosted setup is unchanged.
    magic_link_enabled: bool = True
    password_login_enabled: bool = False
    # Google sign-in is on when both are set. Redirect URI to register in the
    # Google Cloud console: <API origin>/api/auth/google/callback (see
    # docs/32-self-hosting.md).
    google_client_id: str = ""
    google_client_secret: str = ""

    # ── LLM provider (A2, cloud migration) ──────────────────────────────────
    # "anthropic" = direct Anthropic API (NAS/default). "bedrock" = AWS Bedrock
    # EU (eu.anthropic.* inference profiles) for physical EU residency on the
    # sensitive coaching path. Only the client + model id differ; every request
    # shape is identical (verified against Bedrock 2026-08-16).
    # "openrouter" = OpenRouter's EU endpoint (Business plan, in-region
    # routing), still spoken through the Anthropic SDK: its Messages API serves
    # Claude AND other vendors (Mistral, OpenAI via Azure, Gemini via Vertex),
    # so the vendor is chosen per prompt in Admin -> Prompts. Verified live
    # 2026-12-06; see the OpenRouter ADR in docs/13-decisions.md.
    llm_provider: str = "anthropic"  # "anthropic" | "bedrock" | "openrouter"
    # Production OpenRouter key (workspace `Clarumen`, guardrail ZDR-only + EU
    # only). Separate from OPENROUTER_API_KEY below, which is the Model lab's
    # key in the `clarumen-lab` workspace and may reach non-ZDR endpoints with
    # test data. Shared by api, worker and cron.
    openrouter_llm_api_key: str = ""
    # The Anthropic SDK appends /v1/messages. Must be the EU host: the agents
    # layer refuses anything else (see `openrouter_eu_base_url`).
    openrouter_llm_base_url: str = "https://eu.openrouter.ai/api"
    # AWS creds/region for Bedrock (and later KMS). Kept SEPARATE from the
    # STORAGE_* R2 keys. Empty keys → boto3 default chain (e.g. a Render IAM role).
    aws_region: str = "eu-central-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    # ── Mail (AWS SES v2, `aws_region`) ─────────────────────────────────────
    # Resend was removed 2026-09-26. It stored full message *content* in the
    # United States — verified by retrieving a two-day-old magic-link email
    # through its API, sign-in token intact — and for this product the stored
    # body IS a live bearer credential. SES writes no message content at rest
    # unless an archiving configuration set is attached, which this code never
    # sets.
    # SES credentials, kept SEPARATE from the Bedrock AWS_* keys above for the
    # same reason the R2 STORAGE_* keys are: least privilege. The SES key may
    # only `ses:SendEmail` as noreply@clarumen.com and cannot invoke a model;
    # the Bedrock key cannot send mail. Empty → boto3's default chain, which is
    # what local dev and any future instance role use.
    ses_access_key_id: str = ""
    ses_secret_access_key: str = ""
    # Optional SES configuration set — attach one to stream delivery/bounce
    # events (the visibility Resend's dashboard used to give). Leave empty and
    # SES stores nothing; do NOT point this at a set with archiving enabled,
    # which would recreate the content-at-rest problem above.
    ses_configuration_set: str = ""
    # Where segment-lead notifications (/for-coaches, /for-companies "request
    # access" form) are emailed. Best-effort: unset = the lead is still written
    # to access_requests, just no email is sent (mailer logs a warning). Set to
    # the founder inbox in production.
    founder_email: str | None = None
    # Nightly ops digest (services/ops_digest.py): one email to FOUNDER_EMAIL at
    # the end of the 03:00 UTC cron run with the Health figures and tonight's
    # step results. No LLM cost. False stops it without a redeploy of code.
    ops_digest_enabled: bool = True

    # ── Off-platform database backup (2026-08-22) ───────────────────────────
    # Deliberately a SEPARATE R2 bucket and a SEPARATE token from the STORAGE_*
    # pair the app uses for artefacts. Two reasons, and the second is the one
    # that forces it:
    #   1. STORAGE_ACCESS_KEY lives in the shared `clarumen-config` env group,
    #      so every service holds it. A backup those credentials can delete
    #      protects against Render failing, not against anything reaching the
    #      app.
    #   2. R2 has no write-only permission — the narrowest grant is "Object
    #      Read & Write", which includes delete. So deletion protection has to
    #      come from a BUCKET LOCK, and a lock cannot be placed on
    #      `clarumen-artifacts` because Art. 17 erasure needs `delete_prefix`
    #      to keep working there. The backups must live in their own bucket in
    #      order to be lockable at all.
    # All optional: unset → the backup step no-ops with a warning and
    # /admin/health reports `backup_configured: false`. See
    # docs/20-backup-and-restore.md.
    backup_bucket: str = ""
    backup_endpoint_url: str = ""
    backup_access_key: str = ""
    backup_secret_key: str = ""
    # Passphrase for the at-rest encryption of the dump. MUST be escrowed
    # outside Render — a key that only exists inside the system being backed up
    # is worthless in the disaster this exists for.
    backup_encryption_key: str = ""

    # ── Stripe (billing) ──────────────────────────────────────────────────
    # All optional, same house rule as the backup block above: unset → checkout
    # returns a clear error and the webhook 503s, rather than the app failing to
    # boot. Scoped to `clarumen-api` in render.yaml, NOT the shared env group —
    # the worker and cron have no business holding a key that can issue refunds.
    stripe_secret_key: str = ""
    # Stripe signs every webhook with this; it is what makes the public route
    # safe without auth. Different per endpoint, and different between test and
    # live mode — a mismatch fails closed at signature verification.
    stripe_webhook_secret: str = ""
    # Price ids (`price_...`), not amounts. The euro figures live in Stripe so
    # a price change is a dashboard action, not a deploy.
    stripe_price_pro_monthly: str = ""
    # The EUR 69 three-month phase. Its follow-on monthly phase reuses
    # `stripe_price_pro_monthly` — see services/billing.py for why the pass is a
    # two-phase schedule rather than a renewing quarterly plan (Wet van Dam).
    stripe_price_pro_quarterly: str = ""
    # Master switch for SELLING (invite-only free beta, 2026-12-03). False =
    # POST /billing/checkout answers 503 even when live Stripe keys are set, so
    # nobody can be charged by accident. Only checkout is gated: the portal and
    # the webhook stay up so an existing subscriber can always cancel (Dutch law
    # requires cancellation in the same manner as sign-up). Flip together with
    # the frontend's SHOW_PRICES — see docs/26-stripe-go-live.md.
    payments_enabled: bool = False

    # ── Model lab (Admin -> Model lab, 2026-12-03) ────────────────────────
    # OpenRouter key for side-by-side model comparisons, from the
    # `clarumen-lab` workspace (EU only, but Safety Retention allowed, so some
    # providers may keep prompts for abuse monitoring). Admin-only, invented
    # test inputs only: never user data. Unset = the page explains how to
    # enable it and the run endpoint answers 503. Scope it to clarumen-api
    # only, like the Stripe keys. The EU base URL means the lab offers exactly
    # the models production could run; the host is enforced.
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://eu.openrouter.ai/api/v1"

    # Assessment queue (Stage 0 throughput design, 2026-06-06).
    # Global ceiling on in-flight assessments across ALL accounts — the
    # backstop that keeps aggregate Opus concurrency under the org rate
    # limit no matter how many accounts burst. Per-account cap lives in
    # services/assessment_queue.py (ACCOUNT_CAP, pinned at 2).
    assessment_global_concurrency: int = 4
    # Threads per worker container, each running an independent
    # claim→execute loop. Throughput ≈ workers × this, bounded above by
    # the global ceiling. NOTE: the default compose stacks run ONE
    # worker container, so the effective cap is 2 (this value), not the
    # global 4 — reaching the ceiling takes `--scale worker=2`.
    assessment_worker_concurrency: int = 2
    # Visibility timeout. p95 assessment ≈ 2 min; 5 min means a dead
    # worker's job is re-queued by the reaper within one lease window.
    assessment_lease_seconds: int = 300
    # Idle claim-poll interval. The claim probe is index-only when the
    # backlog is empty, so 1.5s costs effectively nothing.
    assessment_poll_seconds: float = 1.5
    # Run the daily maintenance sweep (auth-data retention + rate-limit counter
    # reaping) on an in-process timer inside the worker. True on the NAS/compose
    # stack (no external scheduler). On Render set RETENTION_IN_WORKER=false and
    # run `python -m app.cron` from a Render Cron Job instead, leaving the worker
    # to queue-drain + reaper only (A7, cloud migration).
    retention_in_worker: bool = True

    # Coach session close (agents/coach_wrapup.py, migration 0229): one Haiku
    # call returns the memory operations AND the closing commitment. False
    # falls back to the two separate calls (coach_memory_compact_ops +
    # coach_commitment_extract) without a redeploy of code.
    coach_wrapup_combined: bool = True

    # Job-ad URL extraction (services/url_fetch.py). The endpoint fetches a
    # user-supplied URL server-side, so it is an SSRF surface — these knobs
    # bound the blast radius.
    # Master switch: False makes POST /jobs/extract-url return ok=False
    # (reason="disabled") without ever opening a socket. Lets ops kill the
    # feature without a redeploy if a source starts misbehaving.
    url_extract_enabled: bool = True
    # Sources whose ToS forbid automated access (LinkedIn §8.2 names scrapers
    # AND browser add-ons; Indeed/Glassdoor similar). Matched on the host and
    # any parent domain, so a sub-domain (e.g. uk.indeed.com) is covered. We
    # short-circuit to a "paste instead" hint BEFORE fetching — the only
    # ToS-clean path for these is the user copy/pasting.
    url_extract_deny_domains: list[str] = ["linkedin.com", "indeed.com", "glassdoor.com"]
    # Hard cap on bytes read from the response body. A 50k-char JD is ~50 KB;
    # 2 MB leaves head-room for heavy career-site markup without letting a
    # hostile/looping endpoint stream us to death.
    url_extract_max_bytes: int = 2_000_000
    # Honest, identifiable UA with a contact path — good-citizen crawling and
    # makes our traffic auditable from the other side.
    url_extract_user_agent: str = "ClarumenBot/1.0 (+https://clarumen.com/bot)"

    # Object storage for generated artefacts (services/storage.py). Default is
    # the local filesystem (dev/tests, reusing the old PDF_DIR location); on the
    # cloud set storage_backend="s3" to write to Cloudflare R2 (eu jurisdiction)
    # via the S3 API. Keys are `{account_id}/{filename}` — the DB stores the key,
    # not a filesystem path, so artefacts survive the ephemeral Render disk.
    storage_backend: str = "local"  # "local" | "s3"
    storage_local_root: str = "/data/pdfs"  # LocalStorage root (dev/tests)
    storage_bucket: str = ""
    # R2 EU-jurisdiction S3 endpoint, e.g. https://<acct>.eu.r2.cloudflarestorage.com
    storage_endpoint_url: str | None = None
    storage_region: str = "auto"  # R2 uses "auto"; AWS S3 uses eu-central-1
    # Explicit S3 creds (kept separate from AWS_* so the R2 keys don't collide
    # with the Bedrock/KMS AWS credentials). Empty → boto3's default chain.
    storage_access_key: str = ""
    storage_secret_key: str = ""

    @field_validator("db_url", "db_direct_url")
    @classmethod
    def _pin_psycopg_driver(cls, v: str | None) -> str | None:
        """Managed hosts (Render, Heroku, Neon) hand out `postgres://` URLs;
        SQLAlchemy would default those to psycopg2, which isn't installed. Pin
        the psycopg3 driver the app actually depends on so `fromDatabase` wiring
        works with no manual edit. No-op on sqlite and already-qualified URLs."""
        if v and v.startswith(("postgres://", "postgresql://")) and "+psycopg" not in v:
            return "postgresql+psycopg://" + v.split("://", 1)[1]
        return v

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
