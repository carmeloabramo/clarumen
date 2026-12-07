"""Real-Postgres tests for the combined session wrap-up (migration 0229).

`agents/coach_wrapup.wrap_up_session` folds a closed coach session into memory
and captures its closing commitment, in ONE Haiku call when it can see the whole
session, otherwise with the old separate commitment call. These tests pin which
call runs when, and that the fallbacks never lose a commitment.

Both LLM entry points are stubbed (`coach_memory.call` and
`coach_commitment.call`); prompt lookup, entries, watermark, commitments and
commits are real.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.agents import LLMError
from app.agents import coach_commitment as cc
from app.agents import coach_memory as cm
from app.agents import coach_wrapup as cw
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_commitment import CoachCommitment
from app.models.coach_memory import CoachMemoryEntry
from app.models.coach_session import CoachSession

pytestmark = pytest.mark.pg_integration

_NOW = datetime(2026, 12, 5, 13, 0, tzinfo=UTC)
_COMMITMENT = {
    "next_step": "Email my manager about the secondment",
    "due": "by Friday",
    "obstacle": None,
    "accountability": None,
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
    acct = Account(
        email=f"wrapup-it-{uuid4().hex[:10]}@example.test",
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
    """Records every call as (prompt_kind, user message). `replies` maps a
    prompt kind to a dict (returned as JSON) or an exception (raised)."""

    class _Stub:
        def __init__(self):
            self.calls: list[tuple[str, str]] = []
            self.replies: dict[str, object] = {
                "coach_session_wrapup": {"operations": [], "commitment": None},
                "coach_memory_compact_ops": {"operations": []},
                "coach_commitment_extract": {"commitment": None},
            }

        def __call__(self, agent, db, account_id, *, messages, prompt_kind=None, **kw):
            self.calls.append((prompt_kind, messages[0]["content"]))
            reply = self.replies[prompt_kind]
            if isinstance(reply, Exception):
                raise reply
            return json.dumps(reply)

        @property
        def kinds(self) -> list[str]:
            return [k for k, _ in self.calls]

    stub = _Stub()
    monkeypatch.setattr(cm, "call", stub)
    monkeypatch.setattr(cc, "call", stub)
    monkeypatch.setattr(cw.settings, "coach_wrapup_combined", True)
    return stub


def _turns(*texts: str) -> list[dict]:
    out: list[dict] = []
    for t in texts:
        out.append({"role": "user", "content": t})
        out.append({"role": "assistant", "content": "ok"})
    return out


def _closed_session(db, account, *, messages=None, **kw) -> CoachSession:
    s = CoachSession(
        id=uuid4(),
        account_id=account.id,
        context="coach",
        status="closed",
        messages=messages
        if messages is not None
        else _turns("I want to move into product", "I'll email my manager by Friday"),
        **kw,
    )
    db.add(s)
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


def _commitments(db, session) -> list[CoachCommitment]:
    db.expire_all()
    return list(
        db.query(CoachCommitment).filter(CoachCommitment.coach_session_id == session.id)
    )


def test_one_call_writes_memory_and_commitment(db, account, llm):
    s = _closed_session(db, account)
    llm.replies["coach_session_wrapup"] = {
        "operations": [{"op": "add", "layer": "context", "text": "Wants to move into product"}],
        "commitment": _COMMITMENT,
    }

    cw.wrap_up_session(db, account.id, "coach", s)

    assert llm.kinds == ["coach_session_wrapup"]
    assert _entries(db, account) == ["Wants to move into product"]
    [row] = _commitments(db, s)
    assert row.next_step == _COMMITMENT["next_step"]
    assert row.due == "by Friday"
    assert row.status == "open"
    db.refresh(s)
    assert s.memory_folded_msgs == 4


def test_null_commitment_needs_no_second_call(db, account, llm):
    s = _closed_session(db, account)
    cw.wrap_up_session(db, account.id, "coach", s)
    assert llm.kinds == ["coach_session_wrapup"]
    assert _commitments(db, s) == []


def test_new_commitment_supersedes_the_open_one(db, account, llm):
    first = _closed_session(db, account)
    llm.replies["coach_session_wrapup"] = {"operations": [], "commitment": _COMMITMENT}
    cw.wrap_up_session(db, account.id, "coach", first)

    second = _closed_session(db, account)
    llm.replies["coach_session_wrapup"] = {
        "operations": [],
        "commitment": {"next_step": "Book a call with the hiring manager"},
    }
    cw.wrap_up_session(db, account.id, "coach", second)

    [old] = _commitments(db, first)
    [new] = _commitments(db, second)
    assert old.status == "superseded"
    assert new.status == "open"


def test_switch_off_runs_the_two_separate_calls(db, account, llm, monkeypatch):
    monkeypatch.setattr(cw.settings, "coach_wrapup_combined", False)
    s = _closed_session(db, account)
    llm.replies["coach_commitment_extract"] = {"commitment": _COMMITMENT}

    cw.wrap_up_session(db, account.id, "coach", s)

    assert llm.kinds == ["coach_memory_compact_ops", "coach_commitment_extract"]
    assert len(_commitments(db, s)) == 1


def test_partly_folded_session_keeps_the_separate_commitment_call(db, account, llm):
    """The idle sweep folded the first turns; the close then sees only the tail.
    The commitment must still be read from the whole session."""
    s = _closed_session(
        db,
        account,
        messages=_turns("I'll email my manager by Friday", "Also thinking about pay"),
        memory_folded_msgs=2,
    )
    llm.replies["coach_commitment_extract"] = {"commitment": _COMMITMENT}

    cw.wrap_up_session(db, account.id, "coach", s)

    assert llm.kinds == ["coach_memory_compact_ops", "coach_commitment_extract"]
    memory_msg = llm.calls[0][1]
    commitment_msg = llm.calls[1][1]
    assert "I'll email my manager" not in memory_msg
    assert "I'll email my manager" in commitment_msg
    assert len(_commitments(db, s)) == 1


def test_failed_combined_call_falls_back(db, account, llm):
    s = _closed_session(db, account)
    llm.replies["coach_session_wrapup"] = LLMError("boom")
    llm.replies["coach_commitment_extract"] = {"commitment": _COMMITMENT}

    cw.wrap_up_session(db, account.id, "coach", s)

    assert llm.kinds == ["coach_session_wrapup", "coach_commitment_extract"]
    assert len(_commitments(db, s)) == 1
    db.refresh(s)
    assert s.memory_fold_failures == 1, "the daily sweep must retry the memory fold"
    assert not s.memory_folded_msgs


def test_refused_compaction_keeps_the_commitment(db, account, llm):
    """Still over budget after the retry: memory is left alone, but the
    commitment from the first answer is stored without another call."""
    s = _closed_session(db, account)
    too_long = [{"op": "add", "layer": "core", "text": "x" * 1600}]
    llm.replies["coach_session_wrapup"] = {"operations": too_long, "commitment": _COMMITMENT}

    cw.wrap_up_session(db, account.id, "coach", s)

    assert llm.kinds == ["coach_session_wrapup", "coach_session_wrapup"]
    assert _entries(db, account) == []
    assert len(_commitments(db, s)) == 1
    db.refresh(s)
    assert s.memory_fold_failures == 1


def test_double_close_makes_no_further_calls(db, account, llm):
    s = _closed_session(db, account)
    llm.replies["coach_session_wrapup"] = {"operations": [], "commitment": _COMMITMENT}
    cw.wrap_up_session(db, account.id, "coach", s)
    llm.calls.clear()

    cw.wrap_up_session(db, account.id, "coach", s)

    assert llm.calls == []
    assert len(_commitments(db, s)) == 1


def test_empty_session_makes_no_call(db, account, llm):
    s = _closed_session(db, account, messages=[])
    cw.wrap_up_session(db, account.id, "coach", s)
    assert llm.calls == []


def test_wrapup_prompt_is_seeded_on_haiku(db):
    row = db.execute(
        text("SELECT model, version FROM prompt_templates WHERE kind = 'coach_session_wrapup'")
    ).one()
    assert row.model == "claude-haiku-5-5"  # seeded on Haiku 4.5; 0272 moved it
    assert row.version == 1
