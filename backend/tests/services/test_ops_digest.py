"""Nightly ops digest: attention rules, rendering, send gating, cron wiring."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from app import cron
from app.config import settings
from app.services import ops_digest

NOW = datetime(2026, 12, 8, 3, 5, tzinfo=UTC)


def _healthy() -> dict[str, Any]:
    return {
        "queue_pending": 0,
        "queue_running": 0,
        "queue_stuck": 0,
        "queue_oldest_pending_age_s": None,
        "worker_last_active": None,
        "llm_calls_24h": 200,
        "llm_ok_24h": 200,
        "llm_p95_latency_ms": 4200,
        "last_successful_call": None,
        "spend_today_cents": 300,
        "spend_last_1h_cents": 10,
        "daily_budget_cents": 2000,
        "account_daily_budget_cents": 200,
        "free_account_daily_budget_cents": 100,
        "spend_month_to_date_cents": 2000,
        "spend_month_projected_cents": 6000,
        "monthly_budget_cents": 10000,
        "top_model_today": {"model": "claude-sonnet-5-5", "cents": 250},
        "active_users_24h": 4,
        "active_users_7d": 11,
        "assessments_24h": 6,
        "coach_sessions_24h": 3,
        "free_at_daily_limit_24h": 0,
        "last_backup_at": None,
        "last_backup_age_h": 0,
        "last_backup_bytes": 1024,
        "last_backup_error": None,
        "output_flags_24h": 0,
        "agent_refusals_24h": 1,
    }


OK_STEPS = {"sweeps": "ok", "memory_fold": "ok", "profile_consolidation": "ok", "backup": "ok"}


def test_healthy_night_is_all_clear() -> None:
    assert ops_digest.attention_items(_healthy(), OK_STEPS) == []
    subject, html, text = ops_digest.build(_healthy(), OK_STEPS, NOW)
    assert subject == "Clarumen 2026-12-08: all clear"
    assert "All clear." in text and "All clear." in html
    assert "$3.00 of $20.00 cap" in text


@pytest.mark.parametrize(
    ("change", "steps", "expect"),
    [
        ({}, {**OK_STEPS, "backup": "failed"}, "Cron step 'backup' failed"),
        ({"spend_today_cents": 1500}, OK_STEPS, "75% of the $20.00 daily cap"),
        ({"llm_ok_24h": 190}, OK_STEPS, "LLM success rate 95.0%"),
        ({"last_backup_age_h": None}, OK_STEPS, "No successful off-platform backup"),
        ({"last_backup_age_h": 30}, OK_STEPS, "Last successful backup was 30h ago"),
        ({"last_backup_error": "boom"}, OK_STEPS, "last backup attempt failed"),
        ({"queue_stuck": 2}, OK_STEPS, "2 assessment job(s) stuck"),
        ({"queue_oldest_pending_age_s": 900}, OK_STEPS, "oldest pending job is 15 min old"),
        ({"free_at_daily_limit_24h": 1}, OK_STEPS, "1 free account(s) reached the daily AI limit"),
        ({"output_flags_24h": 3}, OK_STEPS, "3 LLM output flag(s)"),
        ({"spend_month_projected_cents": 12000}, OK_STEPS, "on track for $120.00 this month"),
    ],
)
def test_each_rule_raises_an_item(change: dict, steps: dict, expect: str) -> None:
    items = ops_digest.attention_items({**_healthy(), **change}, steps)
    assert len(items) == 1 and expect in items[0]


def test_subject_counts_items_and_below_threshold_is_quiet() -> None:
    snap = {**_healthy(), "spend_today_cents": 1399, "queue_stuck": 1, "output_flags_24h": 1}
    subject, _, _ = ops_digest.build(snap, OK_STEPS, NOW)
    assert subject == "Clarumen 2026-12-08: 2 things to check"  # 69% spend is not flagged


def test_no_cap_and_no_calls_render() -> None:
    snap = {**_healthy(), "daily_budget_cents": 0, "llm_calls_24h": 0, "llm_ok_24h": 0}
    _, _, text = ops_digest.build(snap, OK_STEPS, NOW)
    assert "(no cap)" in text and "no calls" in text


def test_html_is_escaped() -> None:
    snap = {**_healthy(), "top_model_today": {"model": "<script>x</script>", "cents": 1}}
    _, html, _ = ops_digest.build(snap, OK_STEPS, NOW)
    assert "<script>" not in html and "&lt;script&gt;" in html


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    from app.services import mailer, ops_snapshot

    out: list[dict] = []
    monkeypatch.setattr(ops_snapshot, "collect", lambda db, now=None: _healthy())
    monkeypatch.setattr(mailer, "send_ops_digest", lambda **kw: out.append(kw))
    return out


def test_send_disabled(sent: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ops_digest_enabled", False)
    monkeypatch.setattr(settings, "founder_email", "ops@example.test")
    assert ops_digest.send(None, OK_STEPS) is False and sent == []


def test_send_without_founder_email(sent: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ops_digest_enabled", True)
    monkeypatch.setattr(settings, "founder_email", None)
    assert ops_digest.send(None, OK_STEPS) is False and sent == []


def test_send_hands_digest_to_mailer(sent: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ops_digest_enabled", True)
    monkeypatch.setattr(settings, "founder_email", "ops@example.test")
    assert ops_digest.send(None, OK_STEPS) is True
    assert len(sent) == 1 and sent[0]["subject"].endswith("all clear")


def test_digest_failure_never_fails_the_cron(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(db, steps):
        raise RuntimeError("smtp down")

    monkeypatch.setattr(ops_digest, "send", boom)
    cron.run_digest_step(OK_STEPS)  # must not raise


def test_main_reports_every_step_to_the_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}
    steps = {"sweeps": "ok", "memory_fold": "failed"}
    monkeypatch.setattr(cron, "run_maintenance", lambda db: steps)
    monkeypatch.setattr(cron, "run_backup_step", lambda: "not configured")
    monkeypatch.setattr(cron, "run_digest_step", lambda steps: seen.update(steps))
    monkeypatch.setattr("app.observability.init_sentry", lambda name: False)
    cron.main()
    assert seen == {"sweeps": "ok", "memory_fold": "failed", "backup": "not configured"}


def test_main_marks_sweeps_failed_and_still_digests(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def broken(db):
        raise RuntimeError("sweep broke")

    monkeypatch.setattr(cron, "run_maintenance", broken)
    monkeypatch.setattr(cron, "run_backup_step", lambda: "ok")
    monkeypatch.setattr(cron, "run_digest_step", lambda steps: seen.update(steps))
    monkeypatch.setattr("app.observability.init_sentry", lambda name: False)
    cron.main()
    assert seen == {"sweeps": "failed", "backup": "ok"}


def test_llm_steps_report_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.agents.coach_memory as cm
    import app.agents.profile_consolidator as pc

    def boom(db):
        raise RuntimeError("provider down")

    class _DB:
        def rollback(self) -> None:
            pass

    monkeypatch.setattr(cm, "fold_pending_sessions", boom)
    monkeypatch.setattr(pc, "consolidate_pending_accounts", boom)
    assert cron.run_memory_fold_step(_DB()) == "failed"
    assert cron.run_profile_consolidation_step(_DB()) == "failed"


def test_month_line_renders_with_and_without_a_monthly_line() -> None:
    _, _, text = ops_digest.build(_healthy(), OK_STEPS, NOW)
    assert "Spend this month: $20.00 so far · on track for $60.00 of $100.00" in text
    no_line = {**_healthy(), "monthly_budget_cents": 0, "spend_month_projected_cents": 99999}
    assert ops_digest.attention_items(no_line, OK_STEPS) == []  # no line, no alert
    _, _, text = ops_digest.build(no_line, OK_STEPS, NOW)
    assert "on track for $999.99\n" in text
