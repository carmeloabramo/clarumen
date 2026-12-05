"""Real-Postgres tests for memory dates (migration 0225).

Covers the writes: the compactor dates what it adds or replaces to the
session's last activity (not the fold day), carries a model-supplied
`valid_until`, and is told TODAY and the session date; a user edit re-dates a
line and drops its end date; the coach's memory block shows the dates; and the
migration really did ship compact_ops v2.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.agents import coach_memory as cm
from app.agents.coach import _memory_block
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_memory import CoachMemoryEntry
from app.models.coach_session import CoachSession

pytestmark = pytest.mark.pg_integration

TODAY = date(2026, 12, 5)
SESSION_AT = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)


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
        email=f"mem-dates-it-{uuid4().hex[:10]}@example.test",
        coach_consent_at=SESSION_AT - timedelta(days=30),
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
    class _Stub:
        reply: dict = {"operations": []}
        calls: list[str] = []

    stub = _Stub()
    stub.calls = []

    def fake_call(kind, db, account_id, *, messages, meta=None, **kwargs):
        stub.calls.append(messages[0]["content"])
        return json.dumps(stub.reply)

    monkeypatch.setattr(cm, "call", fake_call)
    return stub


def _closed_session(db, account) -> CoachSession:
    s = CoachSession(
        id=uuid4(),
        account_id=account.id,
        context="coach",
        status="closed",
        messages=[{"role": "user", "content": "Final interview at Acme on 10 December"}],
    )
    db.add(s)
    db.commit()
    db.execute(
        text("UPDATE coach_sessions SET updated_at = :t WHERE id = :i"),
        {"t": SESSION_AT, "i": str(s.id)},
    )
    db.commit()
    db.refresh(s)
    return s


def test_migration_shipped_compact_ops_v2(db):
    row = db.execute(
        text(
            "SELECT version, content FROM prompt_templates "
            "WHERE kind = 'coach_memory_compact_ops'"
        )
    ).first()
    assert row is not None
    assert row.version >= 2
    assert "DATES" in row.content and "valid_until" in row.content


def test_compactor_dates_entries_to_the_session_and_keeps_valid_until(db, account, llm):
    old = CoachMemoryEntry(
        id=uuid4(), account_id=account.id, context="coach",
        text="Interview at Beta next week", source_session_ids=[],
        observed_at=date(2026, 10, 1), valid_until=date(2026, 10, 10),
    )
    db.add(old)
    db.commit()
    s = _closed_session(db, account)
    llm.reply = {
        "operations": [
            {"op": "add", "layer": "context", "text": "Final interview at Acme",
             "valid_until": "2026-12-10"},
            {"op": "replace", "id": str(old.id), "text": "Interviewed at Beta in October"},
        ]
    }

    cm.compact_coach_memory(db, account.id, "coach", s, today=TODAY)

    sent = llm.calls[0]
    assert sent.startswith("TODAY: 2026-12-05\nSESSION DATE: 2026-11-20\n")
    assert "[EXPIRED] (as of 2026-10-01; until 2026-10-10): Interview at Beta" in sent

    rows = {
        e.text: e
        for e in db.query(CoachMemoryEntry).filter(CoachMemoryEntry.account_id == account.id)
    }
    added = rows["Final interview at Acme"]
    assert added.observed_at == date(2026, 11, 20), "dated to the session, not the fold day"
    assert added.valid_until == date(2026, 12, 10)
    rewritten = rows["Interviewed at Beta in October"]
    assert rewritten.observed_at == date(2026, 11, 20)
    assert rewritten.valid_until is None, "a replace without a date clears the old end date"


def test_memory_block_shows_dates_and_flags_expired_lines(db, account):
    db.add_all([
        CoachMemoryEntry(
            id=uuid4(), account_id=account.id, context="coach",
            text="Weighing an offer from Acme", source_session_ids=[],
            observed_at=date(2026, 11, 20), valid_until=date(2020, 1, 1),
        ),
        CoachMemoryEntry(
            id=uuid4(), account_id=account.id, context="_core",
            text="Will not relocate", source_session_ids=[],
            observed_at=date(2026, 9, 2),
        ),
    ])
    db.commit()

    block = _memory_block(db, account.id, "coach")

    assert "- Will not relocate (as of Sep 2026)" in block
    assert (
        "- Weighing an offer from Acme (as of Nov 2026; was expected to hold until 2020-01-01)"
        in block
    )


def test_user_text_edit_redates_and_drops_the_end_date(db, account, monkeypatch):
    from app.api import coach as coach_api

    monkeypatch.setattr(coach_api, "_flag_memory_text", lambda *a, **k: None)
    e = CoachMemoryEntry(
        id=uuid4(), account_id=account.id, context="coach",
        text="Interview at Acme on 10 December", source_session_ids=[],
        observed_at=date(2026, 11, 20), valid_until=date(2026, 12, 10),
    )
    db.add(e)
    db.commit()

    out = coach_api.update_memory_entry(
        e.id, coach_api.MemoryEntryPatch(text="Got the Acme offer"), account=account, db=db
    )

    assert out.pinned is True
    assert out.observed_at == datetime.now(UTC).date()
    assert out.valid_until is None
