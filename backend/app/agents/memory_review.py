"""Weekly coach memory review (migration 0286, nightly-agents plan piece 4).

Coach memory only grows through folds: each session adds and edits entries
about what was said in it. Nothing goes back over the whole memory, so an old
job title, a changed preference or a plan whose date has passed can sit next
to the entry that replaced it, and the coach reads both.

Once a week per account, one call to the `memory_review` prompt (Sonnet 5.5)
reads every layer (`_core` and each context) and returns `remove` and
`replace` operations. Code enforces what the model must not be trusted with:

- no `add`: any is dropped before planning, so the review can only correct;
- pinned entries and invented ids: dropped by the compactor's own
  `_plan_operations`, one by one;
- budget: a plan that would push a layer over its budget (and past its current
  size) is not applied at all;
- a `replace` keeps the entry's "as of" date and, unless the model gives a new
  one, its end date: a correction is not a new observation.

Each applied change is logged with the entry id and the operation, never the
text. Run nightly from `app.cron`: accounts with coach consent, on Today in the
last 30 days, with at least two entries, not reviewed in the last 7 days. The
spend over any 7 days stops at `platform_config.memory_review_weekly_cents`;
0 means the step is off.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.agents import BudgetExceeded, LLMError, _extract_json, _wrap_user_data, call, get_prompt
from app.agents.coach_memory import (
    _CORE_CONTEXT,
    _over_budget,
    _plan_operations,
    _project_sizes,
    _render_entries_for_prompt,
)
from app.models.account import Account
from app.models.coach_memory import CoachMemoryEntry
from app.models.platform import PlatformConfig
from app.models.usage import LLMUsage

log = logging.getLogger(__name__)

PROMPT_KIND = "memory_review"
AGENT = "memory_review"
REVIEW_EVERY_DAYS = 7
ACTIVE_WITHIN_DAYS = 30
MIN_ENTRIES = 2
ACCOUNTS_PER_RUN = 100
_MAX_TOKENS = 2000


def _load_all_entries(db: Session, account_id: UUID) -> list[CoachMemoryEntry]:
    return list(
        db.execute(
            select(CoachMemoryEntry)
            .where(CoachMemoryEntry.account_id == account_id)
            .order_by(CoachMemoryEntry.context, CoachMemoryEntry.created_at, CoachMemoryEntry.id)
        ).scalars()
    )


def _render_memory(entries: list[CoachMemoryEntry], today: date) -> str:
    """Every layer, ``core`` first, each under its own heading."""
    layers: dict[str, list[CoachMemoryEntry]] = {}
    for e in entries:
        layers.setdefault(e.context, []).append(e)
    order = sorted(layers, key=lambda c: (c != _CORE_CONTEXT, c))
    return "\n\n".join(
        f"LAYER {'core' if c == _CORE_CONTEXT else c}:\n"
        + _render_entries_for_prompt(layers[c], today)
        for c in order
    )


def plan_review(
    raw_ops: object, by_id: dict[str, CoachMemoryEntry], today: date
) -> tuple[list[tuple], list[str]]:
    """The model's operations as a plan of removes and replaces only. Adds are
    dropped here; pinned entries and unknown ids by `_plan_operations`."""
    kept: list = []
    rejected: list[str] = []
    for raw in raw_ops if isinstance(raw_ops, list) else []:
        if isinstance(raw, dict) and (raw.get("op") or "").strip().lower() == "add":
            rejected.append("add is not allowed in a review")
            continue
        kept.append(raw)
    plan, more = _plan_operations(kept, by_id, today)
    return plan, rejected + more


def _grows_over_budget(entries: list[CoachMemoryEntry], plan: list[tuple]) -> bool:
    """Would the plan push any layer over its budget AND past its current
    size? A layer already over (it shouldn't be) may still shrink."""
    current: dict[str, list[CoachMemoryEntry]] = {}
    for e in entries:
        current.setdefault(e.context, []).append(e)
    before = {layer: sum(len(e.text) for e in es) for layer, es in current.items()}
    after = _project_sizes(current, plan, _CORE_CONTEXT)
    return any(after[layer] > before.get(layer, 0) for layer in _over_budget(after))


def review_account(
    db: Session, account_id: UUID, *, today: date | None = None
) -> dict[str, int]:
    """One account's review. Applies and commits the plan; stamps
    `coach_memory_reviewed_at` in the same transaction. Raises LLMError
    (incl. BudgetExceeded) with nothing written."""
    today = today or datetime.now(UTC).date()
    entries = _load_all_entries(db, account_id)
    counts = {"removed": 0, "replaced": 0, "rejected": 0}
    if len(entries) >= MIN_ENTRIES:
        by_id = {str(e.id): e for e in entries}
        user = (
            f"TODAY: {today.isoformat()}\n\n"
            "MEMORY:\n" + _wrap_user_data("memory", _render_memory(entries, today))
        )
        meta: dict[str, Any] = {}
        # Literal agent name: Admin -> Prompts reads usage stats by it
        # (tests/test_prompt_usage_registry.py scans for it).
        raw = call(
            "memory_review",
            db,
            account_id,
            system_blocks=[{"type": "text", "text": get_prompt(db, PROMPT_KIND)}],
            messages=[{"role": "user", "content": user}],
            max_tokens=_MAX_TOKENS,
            prompt_kind=PROMPT_KIND,
            meta=meta,
        )
        if meta.get("truncated"):
            raise LLMError(f"memory review truncated (out_tokens={meta.get('out_tokens')})")
        parsed = _extract_json(raw)
        ops = parsed.get("operations") if isinstance(parsed, dict) else None
        plan, rejected = plan_review(ops, by_id, today)
        counts["rejected"] = len(rejected)
        if rejected:
            log.info(
                "memory review: %d op(s) rejected for %s: %s",
                len(rejected), account_id, "; ".join(rejected[:5]),
            )
        if plan and _grows_over_budget(entries, plan):
            log.warning("memory review: plan over budget for %s, memory left unchanged", account_id)
            plan = []
        for action in plan:
            entry = action[1]
            if action[0] == "remove":
                db.delete(entry)
                counts["removed"] += 1
            else:
                _, _, text, valid_until = action
                entry.text = text
                if valid_until is not None:
                    entry.valid_until = valid_until
                counts["replaced"] += 1
            # Ids and operations only: the text is the candidate's.
            log.info("memory review: %s entry %s for account %s", action[0], entry.id, account_id)
    acct = db.get(Account, account_id)
    if acct is not None:
        acct.coach_memory_reviewed_at = datetime.now(UTC)
    db.commit()
    return counts


def weekly_limit_cents(db: Session) -> int:
    row = db.get(PlatformConfig, 1)
    return int(row.memory_review_weekly_cents or 0) if row is not None else 0


def spent_last_7_days_cents(db: Session, now: datetime) -> int:
    return int(
        db.execute(
            select(func.coalesce(func.sum(LLMUsage.cost_cents), 0)).where(
                LLMUsage.agent == AGENT,
                LLMUsage.created_at >= now - timedelta(days=7),
            )
        ).scalar_one()
    )


def due_accounts(db: Session, now: datetime, limit: int = ACCOUNTS_PER_RUN) -> list[UUID]:
    """Consented accounts on Today in the last 30 days, with at least
    ``MIN_ENTRIES`` entries (one not pinned), not reviewed in the last 7 days.
    Never reviewed first, then the longest ago; most recently active breaks ties."""
    counts = (
        select(CoachMemoryEntry.account_id)
        .group_by(CoachMemoryEntry.account_id)
        .having(func.count() >= MIN_ENTRIES)
        .having(func.count().filter(CoachMemoryEntry.pinned.is_(False)) >= 1)
        .subquery()
    )
    return list(
        db.execute(
            select(Account.id)
            .join(counts, counts.c.account_id == Account.id)
            .where(
                Account.coach_consent_at.is_not(None),
                Account.last_home_at >= now - timedelta(days=ACTIVE_WITHIN_DAYS),
                or_(
                    Account.coach_memory_reviewed_at.is_(None),
                    Account.coach_memory_reviewed_at < now - timedelta(days=REVIEW_EVERY_DAYS),
                ),
            )
            .order_by(
                Account.coach_memory_reviewed_at.asc().nulls_first(),
                Account.last_home_at.desc(),
            )
            .limit(limit)
        ).scalars()
    )


def review_due_accounts(db: Session, *, now: datetime | None = None) -> dict[str, int] | None:
    """The nightly sweep. Returns None when the step is off (limit 0), else
    counts. Stops when the last 7 days' review spend reaches the limit; the
    rest wait for the next night."""
    now = now or datetime.now(UTC)
    limit = weekly_limit_cents(db)
    if limit <= 0:
        return None
    totals = {
        "reviewed": 0, "removed": 0, "replaced": 0, "failed": 0,
        "skipped_budget": 0, "stopped_at_limit": 0,
    }
    for aid in due_accounts(db, now):
        if spent_last_7_days_cents(db, now) >= limit:
            totals["stopped_at_limit"] = 1
            break
        try:
            out = review_account(db, aid, today=now.date())
            totals["reviewed"] += 1
            totals["removed"] += out["removed"]
            totals["replaced"] += out["replaced"]
        except BudgetExceeded:
            # The account's own daily limit: nothing spent, try next night.
            db.rollback()
            totals["skipped_budget"] += 1
        except Exception:
            db.rollback()
            totals["failed"] += 1
            log.warning("memory review failed for account %s", aid, exc_info=True)
            # Stamp it anyway: a call that fails after spending must not be
            # retried (and paid for) every night.
            acct = db.get(Account, aid)
            if acct is not None:
                acct.coach_memory_reviewed_at = now
                db.commit()
    return totals
