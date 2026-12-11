"""Nightly profile consolidation: learn from every tab (migration 0228).

For each account with unconsumed `profile_signals`, one call to the
`profile_consolidate` prompt returns:

- add / replace / remove operations over the `_core` coach-memory layer,
  planned and budget-checked with the compactor's own helpers so the same
  invariants hold (pinned entries untouchable, hallucinated ids dropped one by
  one, 1,500-character budget enforced in code with one retry);
- up to three preference suggestions, stored as `suggested` rows in
  `profile_preferences`. They reach no agent until the user confirms each.

Signals are stamped `consumed_at` in the same transaction as the writes, so a
failed run leaves them pending for the next night (retention drops them at 90
days either way). Run from `app.cron.run_maintenance` through
`consolidate_pending_accounts`.
"""

from __future__ import annotations

import difflib
import logging
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import (
    BudgetExceeded,
    LLMError,
    _extract_json,
    _wrap_user_data,
    call,
    get_prompt,
)
from app.agents.coach_memory import (
    _CORE_CONTEXT,
    _load_entries,
    _over_budget,
    _plan_operations,
    _project_sizes,
    _render_entries_for_prompt,
)
from app.models.account import Account
from app.models.coach_memory import CoachMemoryEntry
from app.models.profile_preference import ProfilePreference
from app.models.profile_signal import ProfileSignal

log = logging.getLogger(__name__)

PROMPT_KIND = "profile_consolidate"
# Signals per call. Oldest first; the rest wait for the next night.
MAX_SIGNALS_PER_RUN = 40
# Accounts per nightly run. At ~1-2 cents each this caps a run's cost.
ACCOUNTS_PER_RUN = 200
MAX_SUGGESTIONS_PER_RUN = 3
MAX_SUGGESTION_CHARS = 140
_MAX_TOKENS = 2000
_DIFF_CHARS = 1200


# --- rendering ------------------------------------------------------------------


def _edit_diff(before: str, after: str) -> str:
    """Removed and added lines only, capped. The model needs what the user
    changed, not the whole CV."""
    lines = [
        ln
        for ln in difflib.unified_diff(
            before.splitlines(), after.splitlines(), lineterm="", n=0
        )
        if (ln.startswith("+") or ln.startswith("-"))
        and not ln.startswith("+++")
        and not ln.startswith("---")
        and ln[1:].strip()
    ]
    out = "\n".join(lines)
    return out if len(out) <= _DIFF_CHARS else out[: _DIFF_CHARS - 1] + "…"


def _render_signal(key: str, s: ProfileSignal) -> str:
    p: dict[str, Any] = s.payload or {}
    day = s.created_at.date().isoformat() if s.created_at else "?"
    head = f"{key} [{day}] {s.kind}"
    role = " at ".join(x for x in (p.get("title"), p.get("company")) if x)
    if s.kind == "job_outcome":
        bits = [role or "a role", f"status={p.get('status')}", f"reason={p.get('reason')}"]
        if p.get("pass_driver"):
            bits.append(f"pass_driver={p['pass_driver']}")
        if p.get("fit_score") is not None:
            bits.append(f"fit {p['fit_score']}/10 tier {p.get('tier')}")
        if p.get("note"):
            bits.append(f'note: "{p["note"]}"')
        return f"{head}: " + "; ".join(bits)
    if s.kind == "assessment_gaps":
        gaps = "; ".join(
            f"{g.get('severity')}: {g.get('requirement')} ({g.get('what_is_missing')})"
            for g in p.get("gaps") or []
        )
        return f"{head}: {role or 'a role'} fit {p.get('fit_score')}/10. Gaps: {gaps}"
    if s.kind == "mock_interview_completed":
        qs = " | ".join(
            f"Q{i + 1} score {q.get('score')}: gaps {', '.join(q.get('gaps') or []) or 'none'}"
            for i, q in enumerate(p.get("questions") or [])
        )
        return f"{head}: {role or 'a role'}. {qs}"
    if s.kind in ("tailored_cv_edited", "cover_letter_edited"):
        diff = _edit_diff(p.get("before") or "", p.get("after") or "")
        return f"{head}: {role or 'a document'}\n{diff or '(whitespace only)'}"
    if s.kind == "proposal_dismissed":
        return (
            f"{head}: rejected a suggestion to {p.get('intent')} "
            f"{p.get('target')}.{p.get('field')}: \"{p.get('proposed')}\""
        )
    if s.kind in ("note_saved", "job_note_saved"):
        where = f" about {role}" if role else ""
        via = f" (saved from {p['client']})" if p.get("client") else ""
        return f"{head}: the user's own note{where}{via}: \"{p.get('text')}\""
    if s.kind == "test_result_added":
        bits = [str(p.get("test") or "a test")]
        if p.get("provider"):
            bits.append(f"by {p['provider']}")
        if p.get("taken_on"):
            bits.append(f"taken {p['taken_on']}")
        scores = p.get("scores") or {}
        score_txt = (
            "; scores: " + ", ".join(f"{k}={v}" for k, v in scores.items()) if scores else ""
        )
        return f'{head}: external test result, {" ".join(bits)}: "{p.get("text")}"{score_txt}'
    return f"{head}: {p}"


def _render_preferences(rows: list[ProfilePreference]) -> str:
    groups = {"confirmed": [], "suggested": [], "dismissed": []}
    for r in rows:
        groups.setdefault(r.status, []).append(f"- {r.text}")
    return "\n".join(
        f"{label}:\n" + ("\n".join(groups[status]) or "(none)")
        for status, label in (
            ("confirmed", "CONFIRMED"),
            ("suggested", "SUGGESTED"),
            ("dismissed", "DISMISSED"),
        )
    )


# --- suggestions ----------------------------------------------------------------


def _norm(text: str) -> str:
    return " ".join(text.lower().split()).rstrip(".")


def _evidence_chip(s: ProfileSignal) -> dict[str, Any]:
    p = s.payload or {}
    label = (
        " at ".join(x for x in (p.get("title"), p.get("company")) if x)
        or p.get("test")
        or (p.get("text") or "")[:60]
        or s.kind
    )
    return {
        "kind": s.kind,
        "id": str(s.source_id) if s.source_id else None,
        "label": label[:120],
        "date": s.created_at.date().isoformat() if s.created_at else None,
    }


def _plan_suggestions(
    raw: object,
    existing: list[ProfilePreference],
    signals_by_key: dict[str, ProfileSignal],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate the model's suggestions. Each is kept or dropped on its own."""
    seen = {_norm(p.text) for p in existing}
    plan: list[dict[str, Any]] = []
    rejected: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        if len(plan) >= MAX_SUGGESTIONS_PER_RUN:
            rejected.append("over the per-run cap")
            break
        if not isinstance(item, dict):
            rejected.append("non-object suggestion")
            continue
        text = " ".join(str(item.get("text") or "").split())
        if not text or len(text) > MAX_SUGGESTION_CHARS:
            rejected.append(f"bad length {len(text)}")
            continue
        if _norm(text) in seen:
            rejected.append("duplicate of an existing preference")
            continue
        keys = [k for k in item.get("signals") or [] if isinstance(k, str)]
        evidence = [_evidence_chip(signals_by_key[k]) for k in keys if k in signals_by_key]
        if not evidence:
            # A suggestion has to point at what it came from: that is what the
            # review card shows, and what makes it checkable.
            rejected.append("no valid signal reference")
            continue
        seen.add(_norm(text))
        rationale = " ".join(str(item.get("rationale") or "").split())[:300] or None
        plan.append({"text": text, "rationale": rationale, "evidence": evidence})
    return plan, rejected


# --- the pass -------------------------------------------------------------------


def _pending_signals(db: Session, account_id: UUID) -> list[ProfileSignal]:
    return list(
        db.execute(
            select(ProfileSignal)
            .where(
                ProfileSignal.account_id == account_id,
                ProfileSignal.consumed_at.is_(None),
            )
            .order_by(ProfileSignal.created_at, ProfileSignal.id)
            .limit(MAX_SIGNALS_PER_RUN)
        )
        .scalars()
        .all()
    )


def consolidate_account(
    db: Session, account_id: UUID, *, today: date | None = None
) -> dict[str, int]:
    """One account's nightly pass. Commits on success. Raises LLMError (incl.
    BudgetExceeded) with nothing written, so the signals stay pending."""
    signals = _pending_signals(db, account_id)
    counts = {"signals": len(signals), "memory_ops": 0, "suggestions": 0}
    if not signals:
        return counts

    today = today or datetime.now(UTC).date()
    core_entries = _load_entries(db, account_id, _CORE_CONTEXT)
    by_id = {str(e.id): e for e in core_entries}
    prefs = list(
        db.execute(
            select(ProfilePreference)
            .where(ProfilePreference.account_id == account_id)
            .order_by(ProfilePreference.created_at, ProfilePreference.id)
        )
        .scalars()
        .all()
    )
    keyed = {f"S{i + 1}": s for i, s in enumerate(signals)}
    signal_text = "\n".join(_render_signal(k, s) for k, s in keyed.items())

    system_blocks = [{"type": "text", "text": get_prompt(db, PROMPT_KIND)}]

    def _ask(extra: str = "") -> dict:
        user = (
            f"TODAY: {today.isoformat()}\n\n"
            "CURRENT CORE ENTRIES:\n"
            + _wrap_user_data("core_entries", _render_entries_for_prompt(core_entries, today))
            + "\n\nPREFERENCES:\n"
            + _wrap_user_data("preferences", _render_preferences(prefs))
            + "\n\nSIGNALS:\n"
            + _wrap_user_data("signals", signal_text)
            + extra
        )
        meta: dict = {}
        raw = call(
            "profile_consolidate",
            db,
            account_id,
            system_blocks=system_blocks,
            messages=[{"role": "user", "content": user}],
            max_tokens=_MAX_TOKENS,
            prompt_kind=PROMPT_KIND,
            meta=meta,
        )
        if meta.get("truncated"):
            raise LLMError(f"consolidator truncated (out_tokens={meta.get('out_tokens')})")
        parsed = _extract_json(raw)
        return parsed if isinstance(parsed, dict) else {}

    def _core_only(raw_ops: object) -> list:
        # The pass may only write the core layer: force the layer on adds, so
        # a model that says "context" can't land a fact in some other layer.
        out = []
        for op in raw_ops if isinstance(raw_ops, list) else []:
            if isinstance(op, dict) and (op.get("op") or "").strip().lower() == "add":
                op = {**op, "layer": "core"}
            out.append(op)
        return out

    parsed = _ask()
    plan, rejected = _plan_operations(_core_only(parsed.get("operations")), by_id, today)
    current = {_CORE_CONTEXT: core_entries}
    if _over_budget(_project_sizes(current, plan, _CORE_CONTEXT)):
        over = _over_budget(_project_sizes(current, plan, _CORE_CONTEXT))
        detail = ", ".join(f"{k} by {v} characters" for k, v in over.items())
        parsed = _ask(
            f"\n\nYour previous operations left core memory OVER BUDGET: {detail}. "
            "Return a revised, complete response that fits. Merge related entries "
            "with `replace` and `remove` the leftovers. Do not touch PINNED entries."
        )
        plan, rejected = _plan_operations(_core_only(parsed.get("operations")), by_id, today)
        if _over_budget(_project_sizes(current, plan, _CORE_CONTEXT)):
            # Keep memory as it is rather than evict on the model's behalf. The
            # suggestions are independent of the budget, so they still apply.
            log.warning(
                "consolidator: still over budget for account %s, memory left unchanged",
                account_id,
            )
            plan = []
    if rejected:
        log.info(
            "consolidator: %d memory op(s) rejected for %s: %s",
            len(rejected), account_id, "; ".join(rejected[:5]),
        )

    suggestions, s_rejected = _plan_suggestions(
        parsed.get("preference_suggestions"), prefs, keyed
    )
    if s_rejected:
        log.info(
            "consolidator: %d suggestion(s) rejected for %s: %s",
            len(s_rejected), account_id, "; ".join(s_rejected[:5]),
        )

    for action in plan:
        kind = action[0]
        if kind == "add":
            _, _layer, text, valid_until = action
            db.add(
                CoachMemoryEntry(
                    id=uuid4(),
                    account_id=account_id,
                    context=_CORE_CONTEXT,
                    text=text,
                    pinned=False,
                    source_session_ids=[],
                    observed_at=today,
                    valid_until=valid_until,
                )
            )
        elif kind == "remove":
            db.delete(action[1])
        else:
            _, entry, text, valid_until = action
            entry.text = text
            entry.observed_at = today
            entry.valid_until = valid_until
    for s in suggestions:
        db.add(
            ProfilePreference(
                account_id=account_id,
                text=s["text"],
                status="suggested",
                origin="nightly",
                evidence=s["evidence"],
                rationale=s["rationale"],
            )
        )
    now = datetime.now(UTC)
    for sig in signals:
        sig.consumed_at = now
    db.commit()
    counts["memory_ops"] = len(plan)
    counts["suggestions"] = len(suggestions)
    return counts


def consolidate_pending_accounts(
    db: Session, *, limit: int = ACCOUNTS_PER_RUN
) -> dict[str, int]:
    """The nightly sweep: every account with pending signals, the learning
    switch on and coach consent given, oldest pending signal first."""
    oldest = func.min(ProfileSignal.created_at)
    account_ids = list(
        db.execute(
            select(ProfileSignal.account_id)
            .join(Account, Account.id == ProfileSignal.account_id)
            .where(
                ProfileSignal.consumed_at.is_(None),
                Account.profile_learning_enabled.is_(True),
                Account.coach_consent_at.is_not(None),
            )
            .group_by(ProfileSignal.account_id)
            .order_by(oldest)
            .limit(limit)
        ).scalars()
    )
    totals = {
        "accounts": len(account_ids), "done": 0, "failed": 0, "skipped_budget": 0,
        "memory_ops": 0, "suggestions": 0,
    }
    for aid in account_ids:
        try:
            out = consolidate_account(db, aid)
            totals["done"] += 1
            totals["memory_ops"] += out["memory_ops"]
            totals["suggestions"] += out["suggestions"]
        except BudgetExceeded:
            db.rollback()
            totals["skipped_budget"] += 1
        except Exception:
            db.rollback()
            log.warning("consolidator failed for account %s", aid, exc_info=True)
            totals["failed"] += 1
    return totals
