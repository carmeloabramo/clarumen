"""Real-Postgres tests for the weekly coach memory review (migration 0286).

The LLM is stubbed; what is under test is everything the code must not trust
the model with: no adds, pinned entries, invented ids, the budget, the
"as of" date on a correction, the 7-day selection and the weekly spend limit.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.agents import memory_review as mr
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_memory import CoachMemoryEntry
from app.models.platform import PlatformConfig
from app.models.usage import LLMUsage

pytestmark = pytest.mark.pg_integration

NOW = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
TODAY = NOW.date()
PAST_PLAN = "Had an interview planned at Initech for 3 Nov 2026."


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def accounts(db):
    made: list = []

    def make(*, consent=True, home_days_ago=1, reviewed_days_ago=None) -> Account:
        a = Account(
            email=f"memreview-it-{uuid4().hex[:10]}@example.test",
            coach_consent_at=NOW if consent else None,
            last_home_at=NOW - timedelta(days=home_days_ago),
            coach_memory_reviewed_at=(
                NOW - timedelta(days=reviewed_days_ago) if reviewed_days_ago is not None else None
            ),
        )
        db.add(a)
        db.commit()
        made.append(a.id)
        return a

    yield make
    db.rollback()
    for aid in made:
        db.execute(text("DELETE FROM llm_usage WHERE account_id = :i"), {"i": str(aid)})
        db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(aid)})
    db.commit()


@pytest.fixture()
def weekly_limit(db):
    row = db.get(PlatformConfig, 1)
    before = row.memory_review_weekly_cents

    def set_limit(cents: int) -> None:
        row.memory_review_weekly_cents = cents
        db.commit()

    yield set_limit
    db.rollback()
    row = db.get(PlatformConfig, 1)
    row.memory_review_weekly_cents = before
    db.commit()


def _entry(db, acct, txt, *, context="_core", pinned=False, as_of=date(2026, 6, 1),
           until=None) -> CoachMemoryEntry:
    e = CoachMemoryEntry(
        id=uuid4(), account_id=acct.id, context=context, text=txt, pinned=pinned,
        source_session_ids=[], observed_at=as_of, valid_until=until,
    )
    db.add(e)
    db.commit()
    return e


def _stub(monkeypatch, ops, seen: list | None = None):
    def fake_call(agent, db, account_id, **kw):
        if seen is not None:
            seen.append(kw["messages"][0]["content"])
        return json.dumps({"operations": ops})

    monkeypatch.setattr(mr, "call", fake_call)
    monkeypatch.setattr(mr, "get_prompt", lambda db, kind: "prompt")


def _texts(db, acct) -> set[str]:
    return set(db.execute(
        select(CoachMemoryEntry.text).where(CoachMemoryEntry.account_id == acct.id)
    ).scalars())


def test_contradiction_is_resolved_and_the_rules_hold(db, accounts, monkeypatch) -> None:
    acct = accounts()
    old = _entry(db, acct, "Head of Product at Acme.", as_of=date(2026, 3, 1))
    _entry(db, acct, "Joined Globex as VP Product in Oct 2026.", context="coach",
           as_of=date(2026, 10, 20))
    pinned = _entry(db, acct, "Wants a four-day week.", pinned=True)
    stale = _entry(db, acct, "Interview at Initech on 3 Nov.", context="coach",
                   as_of=date(2026, 10, 1))
    seen: list[str] = []
    _stub(monkeypatch, [
        {"op": "remove", "id": str(old.id), "reason": "contradicted"},
        {"op": "remove", "id": str(pinned.id)},                       # pinned: refused
        {"op": "remove", "id": str(uuid4())},                         # invented: dropped
        {"op": "add", "layer": "core", "text": "Invented fact."},     # add: dropped
        {"op": "replace", "id": str(stale.id), "text": PAST_PLAN},
    ], seen)

    counts = mr.review_account(db, acct.id, today=TODAY)

    assert counts == {"removed": 1, "replaced": 1, "rejected": 3}
    assert _texts(db, acct) == {
        "Joined Globex as VP Product in Oct 2026.",
        "Wants a four-day week.",
        PAST_PLAN,
    }
    db.refresh(stale)
    assert stale.observed_at == date(2026, 10, 1)  # a correction keeps its "as of"
    db.refresh(acct)
    assert acct.coach_memory_reviewed_at is not None
    # Every layer reaches the model, core first, inside the data envelope.
    assert seen[0].index("LAYER core") < seen[0].index("LAYER coach")
    assert "<user_data" in seen[0]


def test_a_plan_that_grows_a_layer_past_its_budget_is_not_applied(
    db, accounts, monkeypatch
) -> None:
    acct = accounts()
    a = _entry(db, acct, "Short fact one.")
    b = _entry(db, acct, "Short fact two.")
    _stub(monkeypatch, [
        {"op": "replace", "id": str(a.id), "text": "x" * 1490},
        {"op": "replace", "id": str(b.id), "text": "y" * 200},
    ])
    counts = mr.review_account(db, acct.id, today=TODAY)
    assert counts["removed"] == counts["replaced"] == 0
    assert _texts(db, acct) == {"Short fact one.", "Short fact two."}


def test_who_is_due(db, accounts) -> None:
    def with_entries(acct, pinned=False):
        _entry(db, acct, "Fact A.", pinned=pinned)
        _entry(db, acct, "Fact B.", pinned=pinned)
        return acct.id

    due_never = with_entries(accounts())
    due_old = with_entries(accounts(reviewed_days_ago=8))
    recent = with_entries(accounts(reviewed_days_ago=3))
    inactive = with_entries(accounts(home_days_ago=45))
    no_consent = with_entries(accounts(consent=False))
    all_pinned = with_entries(accounts(), pinned=True)
    one_entry = accounts()
    _entry(db, one_entry, "Only fact.")

    due = mr.due_accounts(db, NOW, limit=10_000)
    assert due_never in due and due_old in due
    assert due.index(due_never) < due.index(due_old)  # never reviewed first
    for aid in (recent, inactive, no_consent, all_pinned, one_entry.id):
        assert aid not in due


def test_off_at_zero_and_stops_at_the_weekly_limit(
    db, accounts, weekly_limit, monkeypatch
) -> None:
    a, b = accounts(), accounts()
    for acct in (a, b):
        _entry(db, acct, "Fact A.")
        _entry(db, acct, "Fact B.")
    monkeypatch.setattr(mr, "due_accounts", lambda db, now, limit=0: [a.id, b.id])
    _stub(monkeypatch, [])

    weekly_limit(0)
    assert mr.review_due_accounts(db, now=NOW) is None

    weekly_limit(5)
    db.add(LLMUsage(account_id=a.id, agent="memory_review", model="m", input_tokens=1,
                    output_tokens=1, cost_cents=5, latency_ms=1, ok=True,
                    created_at=NOW - timedelta(days=2)))
    db.commit()
    totals = mr.review_due_accounts(db, now=NOW)
    assert totals["reviewed"] == 0 and totals["stopped_at_limit"] == 1

    weekly_limit(100)
    totals = mr.review_due_accounts(db, now=NOW)
    assert totals["reviewed"] == 2


def test_a_failing_account_is_stamped_and_the_next_still_runs(
    db, accounts, weekly_limit, monkeypatch
) -> None:
    a, b = accounts(), accounts()
    for acct in (a, b):
        _entry(db, acct, "Fact A.")
        _entry(db, acct, "Fact B.")
    monkeypatch.setattr(mr, "due_accounts", lambda db, now, limit=0: [a.id, b.id])
    monkeypatch.setattr(mr, "get_prompt", lambda db, kind: "prompt")
    calls: list = []

    def flaky(agent, db, account_id, **kw):
        calls.append(account_id)
        if len(calls) == 1:
            return "not json at all {"
        return json.dumps({"operations": []})

    monkeypatch.setattr(mr, "call", flaky)
    weekly_limit(100)
    totals = mr.review_due_accounts(db, now=NOW)
    assert totals["failed"] == 1 and totals["reviewed"] == 1
    db.refresh(a)
    assert a.coach_memory_reviewed_at is not None  # not retried (and paid) every night
