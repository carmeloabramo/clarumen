"""Real-Postgres tests for the coach-memory fold watermark (migration 0224).

Memory used to be written only from the two close endpoints, so a session the
user simply walked away from was never remembered, and a fold that failed was
dropped. 0224 adds a per-session watermark and a daily sweep. What needs real
Postgres here: the sweep's filter uses `jsonb_array_length`, and the backfill
uses the JSONB `?` operator, neither of which SQLite can run.

The LLM is stubbed at `app.agents.coach_memory.call`; everything else (prompt
lookup, entries, watermark writes, commits) is real.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.agents import BudgetExceeded, LLMError
from app.agents import coach_memory as cm
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_memory import CoachMemory, CoachMemoryEntry
from app.models.coach_session import CoachSession

pytestmark = pytest.mark.pg_integration

_BACKEND = Path(__file__).resolve().parents[2]
_NOW = datetime(2026, 12, 5, 3, 0, tzinfo=UTC)


def _migration_0224():
    path = _BACKEND / "alembic" / "versions" / "0224_coach_memory_fold_watermark.py"
    spec = importlib.util.spec_from_file_location("_m0224", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["_m0224"] = module
    spec.loader.exec_module(module)
    return module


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
    acct = Account(
        email=f"fold-sweep-it-{uuid4().hex[:10]}@example.test",
        coach_consent_at=_NOW - timedelta(days=60),
    )
    db.add(acct)
    db.commit()
    account_id = acct.id
    yield acct
    db.rollback()
    db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(account_id)})
    db.commit()


@pytest.fixture()
def llm(monkeypatch):
    """Stub the compactor's LLM call. Each test sets `llm.reply` (a dict, or an
    exception to raise); every call's user message is recorded."""

    class _Stub:
        reply: object = {"operations": []}
        calls: list[str] = []

    stub = _Stub()
    stub.calls = []

    def fake_call(kind, db, account_id, *, messages, meta=None, **kwargs):
        stub.calls.append(messages[0]["content"])
        if isinstance(stub.reply, Exception):
            raise stub.reply
        return json.dumps(stub.reply)

    monkeypatch.setattr(cm, "call", fake_call)
    return stub


def _turns(*texts: str) -> list[dict]:
    out: list[dict] = []
    for t in texts:
        out.append({"role": "user", "content": t})
        out.append({"role": "assistant", "content": "ok"})
    return out


def _session(db, account, *, status="open", idle_hours=48, messages=None, **kw) -> CoachSession:
    s = CoachSession(
        id=uuid4(),
        account_id=account.id,
        context="coach",
        status=status,
        messages=messages if messages is not None else _turns("I want to move into product"),
        **kw,
    )
    db.add(s)
    db.commit()
    # updated_at is onupdate=now(); set it explicitly to model idleness.
    db.execute(
        text("UPDATE coach_sessions SET updated_at = :t WHERE id = :i"),
        {"t": _NOW - timedelta(hours=idle_hours), "i": str(s.id)},
    )
    db.commit()
    db.refresh(s)
    return s


def _entries(db, account) -> list[str]:
    return [
        r.text
        for r in db.query(CoachMemoryEntry)
        .filter(CoachMemoryEntry.account_id == account.id)
        .order_by(CoachMemoryEntry.created_at, CoachMemoryEntry.id)
    ]


# ── Sweep selection ──────────────────────────────────────────────────────────


def test_idle_open_session_is_folded_and_watermarked(db, account, llm):
    s = _session(db, account, idle_hours=30)
    llm.reply = {"operations": [{"op": "add", "layer": "context", "text": "Wants product"}]}

    counts = cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)

    assert counts["folded"] == 1
    db.refresh(s)
    assert s.memory_folded_msgs == 2
    assert s.status == "open", "the sweep folds; it never closes the user's session"
    assert s.updated_at == _NOW - timedelta(hours=30), (
        "fold bookkeeping must not bump updated_at: it is the idle clock and "
        "the close date the UI shows"
    )
    assert _entries(db, account) == ["Wants product"]

    # Nothing new since: a second run makes no call.
    llm.calls.clear()
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["due"] == 0
    assert llm.calls == []


def test_recently_active_open_session_is_left_alone(db, account, llm):
    _session(db, account, idle_hours=2)
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["due"] == 0
    assert llm.calls == []


def test_closed_session_is_due_however_recent(db, account, llm):
    _session(db, account, status="closed", idle_hours=1)
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["folded"] == 1


def test_no_consent_no_fold(db, account, llm):
    account.coach_consent_at = None
    db.commit()
    _session(db, account, idle_hours=48)
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["due"] == 0
    assert llm.calls == []


def test_resumed_session_refolds_only_new_turns(db, account, llm):
    s = _session(db, account, idle_hours=48)
    cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)
    assert "I want to move into product" in llm.calls[-1]

    s.messages = list(s.messages) + _turns("Actually my manager offered a promotion")
    db.commit()
    db.execute(
        text("UPDATE coach_sessions SET updated_at = :t WHERE id = :i"),
        {"t": _NOW - timedelta(hours=30), "i": str(s.id)},
    )
    db.commit()

    llm.calls.clear()
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["folded"] == 1
    sent = llm.calls[-1]
    assert "manager offered a promotion" in sent
    assert "I want to move into product" not in sent, "turns already folded are not resent"
    db.refresh(s)
    assert s.memory_folded_msgs == 4


def test_synthesis_after_idle_fold_makes_session_due_again(db, account, llm):
    s = _session(db, account, idle_hours=48)
    cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)
    s.synthesis = {"themes": ["product pivot"]}
    s.status = "closed"
    db.commit()

    llm.calls.clear()
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["folded"] == 1
    assert "product pivot" in llm.calls[-1]
    db.refresh(s)
    assert s.memory_folded_synthesis is True


# ── Failures and retries ─────────────────────────────────────────────────────


def test_llm_error_is_counted_and_retried_until_the_cap(db, account, llm):
    s = _session(db, account, idle_hours=48)
    llm.reply = LLMError("provider down")

    for attempt in range(1, cm.MAX_FOLD_FAILURES + 1):
        assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["failed"] == 1
        db.refresh(s)
        assert s.memory_fold_failures == attempt
        assert s.memory_folded_msgs is None

    counts = cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)
    assert counts["due"] == 0, "stops at the cap"


def test_budget_refusal_does_not_burn_a_retry(db, account, llm):
    s = _session(db, account, idle_hours=48)
    llm.reply = BudgetExceeded("account", "daily budget")

    counts = cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)

    assert counts["skipped_budget"] == 1
    db.refresh(s)
    assert s.memory_fold_failures == 0


def test_still_over_budget_raises_and_keeps_prior_memory(db, account, llm):
    s = _session(db, account, idle_hours=48)
    huge = "x" * (cm._CONTEXT_BUDGET_CHARS + 10)
    llm.reply = {"operations": [{"op": "add", "layer": "context", "text": huge}]}

    with pytest.raises(cm.CompactionRefused):
        cm.compact_coach_memory(db, account.id, "coach", s)
    assert len(llm.calls) == 2, "one consolidation retry, then refuse"
    db.rollback()
    db.refresh(s)
    assert s.memory_folded_msgs is None, "a refused fold must stay due"
    assert _entries(db, account) == []

    llm.calls.clear()
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["failed"] == 1
    db.refresh(s)
    assert s.memory_fold_failures == 1


def test_success_resets_the_failure_count(db, account, llm):
    s = _session(db, account, idle_hours=48, memory_fold_failures=2)
    llm.reply = {"operations": []}
    assert cm.fold_pending_sessions(db, now=_NOW, account_id=account.id)["folded"] == 1
    db.refresh(s)
    assert s.memory_fold_failures == 0
    assert s.memory_folded_msgs == 2


# ── Deploy window and backfill ───────────────────────────────────────────────


def test_session_folded_by_an_old_instance_is_adopted_not_refolded(db, account, llm):
    s = _session(db, account, status="closed", idle_hours=1)
    db.add(
        CoachMemory(
            id=uuid4(),
            account_id=account.id,
            context="coach",
            digest_md="",
            source_session_ids=[],
            entry_source_session_ids=[str(s.id)],
        )
    )
    db.commit()

    assert cm.compact_coach_memory(db, account.id, "coach", s) is None
    assert llm.calls == []
    db.refresh(s)
    assert s.memory_folded_msgs == 2


def test_backfill_watermarks_folded_and_stale_sessions_only(db, account):
    m = _migration_0224()
    folded_new = _session(db, account, status="closed", idle_hours=5)
    folded_legacy = _session(db, account, status="closed", idle_hours=5)
    stale = _session(db, account, status="closed", idle_hours=24 * 45)
    recent_unfolded = _session(db, account, status="closed", idle_hours=5)
    db.add(
        CoachMemory(
            id=uuid4(),
            account_id=account.id,
            context="coach",
            digest_md="",
            source_session_ids=[str(folded_legacy.id)],
            entry_source_session_ids=[str(folded_new.id)],
        )
    )
    db.commit()

    db.execute(text(m.BACKFILL_FOLDED_SQL))
    db.execute(text(m.BACKFILL_STALE_SQL))
    db.commit()

    for s in (folded_new, folded_legacy, stale, recent_unfolded):
        db.refresh(s)
    assert folded_new.memory_folded_msgs == 2
    assert folded_legacy.memory_folded_msgs == 2
    assert stale.memory_folded_msgs == 2, "old never-folded sessions are skipped, not folded"
    assert recent_unfolded.memory_folded_msgs is None, "recent unfolded sessions stay due"
