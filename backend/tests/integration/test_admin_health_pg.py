"""Real-Postgres test for the extended admin Health snapshot.

`admin_health` uses Postgres-only SQL (`percentile_cont(...) WITHIN GROUP`,
`EXTRACT(epoch ...)` via the timedelta math, partial-state aggregates), and
the models use PG-UUID columns so no tables exist on the SQLite unit DB.
Runs only in the CI `backend-pg` job (marker `pg_integration`), after
`alembic upgrade head`. Calls the handler directly, the way
`test_perf_aggregates_pg.py` exercises `account_metrics` / `usage_summary`.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.api.admin import admin_health
from app.db import SessionLocal
from app.models.account import Account
from app.models.assessment_queue import AssessmentQueue
from app.models.coach_session import CoachSession
from app.models.job import Job
from app.models.usage import LLMUsage

pytestmark = pytest.mark.pg_integration

# Every key the frontend `Health` type depends on. A dropped key here breaks
# the page silently, so the contract is asserted explicitly.
EXPECTED_KEYS = {
    "llm_configured", "llm_provider", "llm_region",
    "default_model", "default_model_resolved", "prompt_kinds_loaded",
    "database_ok", "database_ping_ms",
    "queue_pending", "queue_running", "queue_stuck",
    "queue_oldest_pending_age_s", "worker_last_active",
    "llm_calls_24h", "llm_ok_24h", "llm_p95_latency_ms", "last_successful_call",
    "spend_today_cents", "spend_last_1h_cents",
    "daily_budget_cents", "account_daily_budget_cents", "free_account_daily_budget_cents",
    "spend_month_to_date_cents", "spend_month_projected_cents", "monthly_budget_cents",
    "paid_allowance_cents", "paid_allowance_running_low", "paid_allowance_reached",
    "top_model_today",
    "active_users_24h", "active_users_7d", "assessments_24h", "coach_sessions_24h",
    "free_at_daily_limit_24h", "founder_email_configured",
    "last_backup_at", "last_backup_age_h", "last_backup_bytes", "last_backup_error",
    "output_flags_24h", "agent_refusals_24h",
    # dict {classifier: count} of process-local fail-opens — not an int.
    "classifier_fail_open_since_start",
}


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def account(db):
    a = Account(email=f"health-it-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()  # cascades to jobs / usage / coach_sessions / assessment_queue


def test_founder_email_configured_reflects_both_halves(db, account, monkeypatch) -> None:
    """`founder_email_configured` must require BOTH a destination and a sender.

    A founder email with no mail credential sends nothing; a credential with no
    destination has nowhere to send. Reporting either alone as configured would
    be a false green on the one field whose job is to reveal that the nightly
    digest is not being delivered.

    The sender is SES since 2026-09-26: either the SES send-only key or the
    general AWS key counts. This test set `resend_api_key` until then, and has
    failed since Resend left `Settings` (the model rejects unknown fields, so
    `raising=False` never helped).
    """
    from app.config import settings as _settings

    for founder, ses_key, aws_key, expected in (
        ("ops@example.test", "AKIA_SES_TEST", "", True),
        ("ops@example.test", "", "AKIA_AWS_TEST", True),
        (None, "AKIA_SES_TEST", "", False),
        ("ops@example.test", "", "", False),
        (None, "", "", False),
    ):
        monkeypatch.setattr(_settings, "founder_email", founder)
        monkeypatch.setattr(_settings, "ses_access_key_id", ses_key)
        monkeypatch.setattr(_settings, "aws_access_key_id", aws_key)
        h = admin_health(_=uuid4(), db=db)
        assert h["founder_email_configured"] is expected, (
            f"founder={founder!r} ses={ses_key!r} aws={aws_key!r} should report {expected}"
        )


def test_llm_configured_is_provider_aware(db, account, monkeypatch) -> None:
    """The 2026-08-22 regression, pinned. This field used to read
    `bool(os.environ.get("ANTHROPIC_API_KEY"))`, which went false at the Bedrock
    cutover and rendered a red "LLM calls will fail" above rows showing 7/7
    successful calls. Under bedrock the API key is legitimately absent and the
    answer must still be True.
    """
    from app.config import settings as _settings

    monkeypatch.setattr(_settings, "llm_provider", "bedrock")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    h = admin_health(_=uuid4(), db=db)
    assert h["llm_configured"] is True, "bedrock does not use ANTHROPIC_API_KEY"
    assert h["llm_provider"] == "bedrock"
    assert h["llm_region"] is not None, "EU residency is worth showing on this page"

    monkeypatch.setattr(_settings, "llm_provider", "anthropic")
    h = admin_health(_=uuid4(), db=db)
    assert h["llm_configured"] is False, "direct API with no key is genuinely broken"
    assert h["llm_region"] is None, "region is meaningless off bedrock"


def test_default_model_reports_what_actually_runs(db, account, monkeypatch) -> None:
    """`default_model` is the logical name; `default_model_resolved` is the id
    sent to the provider. Under Bedrock these differ: the default
    claude-sonnet-5-5 (since 0272) is sent as eu.anthropic.claude-sonnet-4-6,
    because the 5.5 models are not enabled on the AWS account. The page once
    reported only the logical name and so claimed the platform runs a model it
    does not.
    """
    from app.config import settings as _settings

    monkeypatch.setattr(_settings, "llm_provider", "bedrock")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    h = admin_health(_=uuid4(), db=db)

    assert h["default_model"] == "claude-sonnet-5-5"
    assert h["default_model_resolved"] == "eu.anthropic.claude-sonnet-4-6"
    assert h["default_model_resolved"].startswith("eu.anthropic."), (
        "under bedrock the resolved id must be an EU inference profile"
    )
    assert h["default_model_resolved"] != h["default_model"], (
        "if these ever match under bedrock the mapping has silently changed"
    )


def test_backup_health_reports_outcome_not_configuration(db, account) -> None:
    """The 2026-08-22 defect, pinned.

    This row used to read `settings.backup_*` — which `clarumen-api` can never
    see, because the backup credentials are deliberately scoped to
    `clarumen-cron` alone. It reported "NOT SET" permanently regardless of setup.
    Reading a row the cron wrote crosses that boundary, and answers the more
    useful question: when did a backup last actually succeed.
    """
    from datetime import UTC, datetime, timedelta

    from app.models.backup_run import BackupRun

    # No runs recorded -> "never", not "misconfigured".
    db.execute(text("DELETE FROM backup_runs"))
    db.commit()
    h = admin_health(_=uuid4(), db=db)
    assert h["last_backup_at"] is None
    assert h["last_backup_age_h"] is None

    # A success 3 hours ago.
    db.add(BackupRun(
        started_at=datetime.now(UTC) - timedelta(hours=3),
        finished_at=datetime.now(UTC) - timedelta(hours=3),
        ok=True, object_key="daily/x.dump.enc", size_bytes=1536,
    ))
    db.commit()
    h = admin_health(_=uuid4(), db=db)
    assert h["last_backup_age_h"] == 3
    assert h["last_backup_bytes"] == 1536
    assert h["last_backup_error"] is None

    # A FAILURE after it. The age must still reflect the last SUCCESS — a failed
    # attempt does not reset the clock — while the error surfaces separately.
    db.add(BackupRun(
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        ok=False, error="pg_dump exited 1: connection refused",
    ))
    db.commit()
    h = admin_health(_=uuid4(), db=db)
    assert h["last_backup_age_h"] == 3, "a failed attempt must not look like a fresh backup"
    assert "connection refused" in h["last_backup_error"]

    db.execute(text("DELETE FROM backup_runs"))
    db.commit()


def test_health_contract_and_types(db, account) -> None:
    """The snapshot returns every key the page reads, with sane types — even
    on an essentially empty window (global counts may be non-zero from other
    rows, so types are asserted, not exact values)."""
    h = admin_health(_=uuid4(), db=db)

    assert set(h) == EXPECTED_KEYS, "health payload key set drifted from the page contract"
    assert h["database_ok"] is True
    assert isinstance(h["database_ping_ms"], int) and h["database_ping_ms"] >= 0
    for k in ("queue_pending", "queue_running", "queue_stuck",
              "llm_calls_24h", "llm_ok_24h", "spend_today_cents",
              "spend_last_1h_cents", "daily_budget_cents",
              "active_users_24h", "active_users_7d", "assessments_24h",
              "coach_sessions_24h", "free_at_daily_limit_24h", "output_flags_24h",
              "agent_refusals_24h", "spend_month_to_date_cents",
              "spend_month_projected_cents", "monthly_budget_cents",
              "paid_allowance_cents", "paid_allowance_running_low", "paid_allowance_reached"):
        assert isinstance(h[k], int), f"{k} should be int, got {type(h[k])}"
    free_cap = h["free_account_daily_budget_cents"]
    assert free_cap is None or isinstance(free_cap, int)
    assert h["spend_month_projected_cents"] >= h["spend_month_to_date_cents"] >= 0
    # Nullable fields: None or the right type.
    age = h["queue_oldest_pending_age_s"]
    assert age is None or isinstance(age, int)
    # Classifier fail-open counters: a {classifier_name: int} dict.
    cfo = h["classifier_fail_open_since_start"]
    assert isinstance(cfo, dict) and all(isinstance(v, int) for v in cfo.values())
    assert h["llm_p95_latency_ms"] is None or isinstance(h["llm_p95_latency_ms"], int)
    top = h["top_model_today"]
    assert top is None or set(top) == {"model", "cents"}


def test_health_reflects_seeded_rows(db, account) -> None:
    """Seed two LLM calls (one failed), a pending queue row, and a coach
    session; the global 24h aggregates must move by at least those amounts."""
    base = dict(model="claude-test-health", latency_ms=42)
    db.add_all([
        LLMUsage(account_id=account.id, agent="coach", input_tokens=100,
                 output_tokens=50, cost_cents=7, ok=True, **base),
        LLMUsage(account_id=account.id, agent="coach", input_tokens=200,
                 output_tokens=80, cost_cents=11, ok=False, **base),
    ])
    job = Job(account_id=account.id, raw_text="health-it " + uuid4().hex)
    db.add(job)
    db.flush()
    db.add(AssessmentQueue(job_id=job.id, account_id=account.id, state="pending"))
    db.add(CoachSession(account_id=account.id))
    db.commit()

    h = admin_health(_=uuid4(), db=db)

    # Global windowed counts — other tests may share the window, so >=.
    assert h["llm_calls_24h"] >= 2
    assert h["llm_ok_24h"] >= 1
    assert h["spend_today_cents"] >= 18
    assert h["spend_last_1h_cents"] >= 18
    assert h["llm_p95_latency_ms"] is not None  # rows exist → percentile defined
    assert h["queue_pending"] >= 1
    assert h["queue_oldest_pending_age_s"] is not None
    assert h["coach_sessions_24h"] >= 1
    # The freshly-seeded ok=True call is the most recent successful one.
    assert h["last_successful_call"] is not None
