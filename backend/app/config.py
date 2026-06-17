from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    db_url: str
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
    # correct for the single-host NAS deploy and local dev. Set to
    # ".clarumen.io" at the Vercel/Fly cutover so the apex frontend and
    # the api. subdomain share the session (improvement-report P2; the
    # split fails auth without it). Threaded into every set_cookie AND
    # delete_cookie — a delete with a mismatched Domain silently no-ops.
    cookie_domain: str | None = None
    base_url: str = "http://localhost:8080"
    resend_api_key: str = ""
    # Where segment-lead notifications (/for-coaches, /for-companies "request
    # access" form) are emailed. Best-effort: unset = the lead is still written
    # to access_requests, just no email is sent (mailer logs a warning). Set to
    # the founder inbox in production.
    founder_email: str | None = None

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

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
