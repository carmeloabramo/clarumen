"""Nightly ops digest: one email to the founder after the 03:00 UTC cron run.

Same figures as Admin -> Health (both read `services/ops_snapshot.collect`),
plus the outcome of each cron step that just ran. The subject line says
whether anything needs a look, so a quiet night can be skipped unread.

Classifier fail-open counters are NOT included: they live in the api process's
memory and the cron is a different process. Those already page the founder in
real time (`classifier_health`, 5 failures in 10 minutes).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from html import escape
from typing import Any

from sqlalchemy.orm import Session

from app.config import settings

log = logging.getLogger(__name__)

# Thresholds mirror the Health page's tones (frontend AdminHealth.tsx).
BUDGET_WARN_PCT = 70
LLM_OK_WARN_PCT = 99.0
BACKUP_WARN_H = 26
QUEUE_BEHIND_S = 600


def _usd(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def attention_items(snap: dict[str, Any], steps: dict[str, str]) -> list[str]:
    """What needs a look, as short plain-text lines. Empty means all clear."""
    items: list[str] = []
    for name, outcome in steps.items():
        if outcome == "failed":
            items.append(f"Cron step '{name}' failed tonight (see Sentry / cron logs).")
    limit = snap["daily_budget_cents"]
    spent = snap["spend_today_cents"]
    if limit > 0 and spent * 100 >= limit * BUDGET_WARN_PCT:
        pct = spent * 100 // limit
        items.append(f"Spend {_usd(spent)} is {pct}% of the {_usd(limit)} daily cap.")
    month_cap = snap.get("monthly_budget_cents") or 0
    projected = snap.get("spend_month_projected_cents") or 0
    if month_cap > 0 and projected >= month_cap:
        items.append(
            f"Spend is on track for {_usd(projected)} this month, "
            f"over the {_usd(month_cap)} monthly line."
        )
    reached = snap.get("paid_allowance_reached") or 0
    if reached:
        items.append(
            f"{reached} paid account(s) used their whole AI allowance; "
            "their AI features are paused until it renews."
        )
    calls, ok = snap["llm_calls_24h"], snap["llm_ok_24h"]
    if calls > 0 and ok * 100 / calls < LLM_OK_WARN_PCT:
        items.append(
            f"LLM success rate {ok * 100 / calls:.1f}% "
            f"({calls - ok} of {calls} calls failed)."
        )
    age = snap["last_backup_age_h"]
    if age is None:
        items.append("No successful off-platform backup on record.")
    elif age > BACKUP_WARN_H:
        items.append(f"Last successful backup was {age}h ago.")
    if snap["last_backup_error"]:
        items.append("The last backup attempt failed.")
    if snap["queue_stuck"]:
        items.append(f"{snap['queue_stuck']} assessment job(s) stuck (lease expired).")
    oldest = snap["queue_oldest_pending_age_s"]
    if oldest is not None and oldest > QUEUE_BEHIND_S:
        items.append(f"Assessment queue behind: oldest pending job is {oldest // 60} min old.")
    if snap["free_at_daily_limit_24h"]:
        items.append(
            f"{snap['free_at_daily_limit_24h']} free account(s) reached the daily AI limit "
            "in the last 24h. Real use can't, so check them in Admin -> Accounts."
        )
    if snap["output_flags_24h"]:
        items.append(f"{snap['output_flags_24h']} LLM output flag(s) in the last 24h.")
    return items


def build(
    snap: dict[str, Any], steps: dict[str, str], now: datetime | None = None
) -> tuple[str, str, str]:
    """Return (subject, html, text)."""
    now = now or datetime.now(UTC)
    items = attention_items(snap, steps)
    day = now.strftime("%Y-%m-%d")
    subject = (
        f"Clarumen {day}: all clear"
        if not items
        else f"Clarumen {day}: {len(items)} thing{'s' if len(items) != 1 else ''} to check"
    )
    calls = snap["llm_calls_24h"]
    ok_rate = f"{snap['llm_ok_24h'] * 100 / calls:.1f}% ok" if calls else "no calls"
    p95 = snap["llm_p95_latency_ms"]
    top = snap["top_model_today"]
    age = snap["last_backup_age_h"]
    spent, cap = snap["spend_today_cents"], snap["daily_budget_cents"]
    spend_line = f"{_usd(spent)} of {_usd(cap)} cap" if cap > 0 else f"{_usd(spent)} (no cap)"
    mtd = snap.get("spend_month_to_date_cents") or 0
    projected = snap.get("spend_month_projected_cents") or 0
    month_cap = snap.get("monthly_budget_cents") or 0
    month_line = f"{_usd(mtd)} so far · on track for {_usd(projected)}" + (
        f" of {_usd(month_cap)}" if month_cap > 0 else ""
    )
    calls_line = f"{calls} · {ok_rate}" + (f" · p95 {p95 / 1000:.1f}s" if p95 else "")
    rows: list[tuple[str, str]] = [
        ("Spend (24h)", spend_line),
        ("Spend (last 1h)", _usd(snap["spend_last_1h_cents"])),
        ("Spend this month", month_line),
        ("Paid allowance", (
            f"{_usd(snap['paid_allowance_cents'])} per 30 days · "
            f"{snap['paid_allowance_running_low']} at 80%+ · "
            f"{snap['paid_allowance_reached']} reached"
        ) if snap.get("paid_allowance_cents") else "off"),
        ("Top model (24h)", f"{top['model']} · {_usd(top['cents'])}" if top else "-"),
        ("LLM calls (24h)", calls_line),
        ("Active users (Home visits)",
            f"{snap['active_users_24h']} (24h) · {snap['active_users_7d']} (7d)"),
        ("Assessments (24h)", str(snap["assessments_24h"])),
        ("Coach sessions started (24h)", str(snap["coach_sessions_24h"])),
        ("Queue", f"{snap['queue_pending']} pending · {snap['queue_running']} running · "
            f"{snap['queue_stuck']} stuck"),
        ("Backup", "never" if age is None else f"{age}h ago"),
        ("Accounts at a limit (24h)",
            f"{snap['free_at_daily_limit_24h']} free at the daily limit · "
            f"{snap.get('paid_allowance_reached', 0)} paid at the allowance"),
        ("Output flags / refusals (24h)",
            f"{snap['output_flags_24h']} / {snap['agent_refusals_24h']}"),
        ("Tonight's cron steps", ", ".join(f"{k}: {v}" for k, v in steps.items()) or "-"),
    ]
    note = ("Classifier fail-open is not in this email (api-process memory); "
            "it pages you live at 5 failures in 10 minutes.")

    html_items = (
        "<p><strong>All clear.</strong></p>" if not items
        else "<p><strong>To check:</strong></p><ul>"
        + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>"
    )
    html_rows = "".join(
        f"<tr><td style='padding:2px 12px 2px 0;color:#666'>{escape(k)}</td>"
        f"<td>{escape(v)}</td></tr>" for k, v in rows
    )
    html = (
        html_items + f"<table>{html_rows}</table>"
        + f"<p style='color:#666;font-size:12px'>{escape(note)}"
        + "<br>Live view: Admin &rarr; Health.</p>"
    )
    text = "\n".join(
        (["All clear."] if not items else ["To check:"] + [f"- {i}" for i in items])
        + [""] + [f"{k}: {v}" for k, v in rows] + ["", note]
    )
    return subject, html, text


def send(db: Session, steps: dict[str, str]) -> bool:
    """Collect, build and email the digest. True when handed to the mailer."""
    if not settings.ops_digest_enabled:
        log.info("ops digest disabled (OPS_DIGEST_ENABLED=false)")
        return False
    if not settings.founder_email:
        log.warning("FOUNDER_EMAIL not set — ops digest not sent")
        return False
    from app.services import mailer, ops_snapshot

    subject, html, text = build(ops_snapshot.collect(db), steps)
    mailer.send_ops_digest(subject=subject, html=html, text=text)
    return True
