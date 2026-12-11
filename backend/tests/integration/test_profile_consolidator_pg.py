"""Real-Postgres tests for the nightly consolidation pass (migration 0228).

The LLM is stubbed; what is under test is everything the code must not trust
the model with: pinned entries, the core-only rule, the budget, suggestion
validation and de-duplication, consumption, and the account filter.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.agents import BudgetExceeded, LLMError
from app.agents import profile_consolidator as pc
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_memory import CoachMemoryEntry
from app.models.profile_preference import ProfilePreference
from app.models.profile_signal import ProfileSignal
from app.services import profile_signals

pytestmark = pytest.mark.pg_integration

TODAY = date(2026, 12, 6)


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

    def make(*, consent=True, learning=True) -> Account:
        a = Account(
            email=f"consol-it-{uuid4().hex[:10]}@example.test",
            coach_consent_at=datetime.now(UTC) if consent else None,
            profile_learning_enabled=learning,
        )
        db.add(a)
        db.commit()
        made.append(a.id)
        return a

    yield make
    db.rollback()
    for aid in made:
        db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(aid)})
    db.commit()


@pytest.fixture()
def llm(monkeypatch):
    class _Stub:
        replies: list = []
        prompts: list[str] = []

    stub = _Stub()
    stub.replies, stub.prompts = [], []

    def fake_call(kind, db, account_id, *, messages, meta=None, **kwargs):
        stub.prompts.append(messages[0]["content"])
        reply = stub.replies.pop(0) if len(stub.replies) > 1 else stub.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply)

    monkeypatch.setattr(pc, "call", fake_call)
    return stub


def _outcome(db, a, *, reason="passed", driver="location", title="PM", note=None):
    profile_signals.record(
        db, a.id, source="jobs", source_id=uuid4(), kind="job_outcome",
        payload={"title": title, "company": "Acme", "status": "rejected", "reason": reason,
                 "pass_driver": driver, "note": note, "fit_score": 7, "tier": "B"},
    )
    db.commit()


def _signals(db, aid):
    db.expire_all()
    return list(
        db.execute(select(ProfileSignal).where(ProfileSignal.account_id == aid)).scalars()
    )


def _core(db, aid):
    db.expire_all()
    return list(
        db.execute(
            select(CoachMemoryEntry).where(
                CoachMemoryEntry.account_id == aid, CoachMemoryEntry.context == "_core"
            )
        ).scalars()
    )


def _prefs(db, aid):
    db.expire_all()
    return list(
        db.execute(
            select(ProfilePreference).where(ProfilePreference.account_id == aid)
        ).scalars()
    )


def test_writes_core_memory_and_suggestions_and_consumes(db, accounts, llm):
    a = accounts()
    _outcome(db, a, title="PM Berlin")
    _outcome(db, a, title="PM Paris", note="Won't move abroad")
    llm.replies = [{
        "operations": [
            {"op": "add", "layer": "context", "text": "Passed on 2 roles needing relocation."}
        ],
        "preference_suggestions": [
            {"text": "Won't relocate abroad.", "rationale": "You passed on 2 roles.",
             "signals": ["S1", "S2"]},
        ],
    }]
    out = pc.consolidate_account(db, a.id, today=TODAY)
    assert out == {"signals": 2, "memory_ops": 1, "suggestions": 1}

    [entry] = _core(db, a.id)  # "context" layer was forced to core
    assert entry.text == "Passed on 2 roles needing relocation."
    assert entry.observed_at == TODAY and entry.pinned is False

    [pref] = _prefs(db, a.id)
    assert (pref.status, pref.origin) == ("suggested", "nightly")
    assert [e["label"] for e in pref.evidence] == ["PM Berlin at Acme", "PM Paris at Acme"]
    assert all(s.consumed_at is not None for s in _signals(db, a.id))

    prompt = llm.prompts[0]
    assert "TODAY: 2026-12-06" in prompt
    assert 'S2 [' in prompt and 'note: "Won\'t move abroad"' in prompt
    assert '<user_data label="signals">' in prompt


def test_pinned_entries_and_unknown_ids_are_protected(db, accounts, llm):
    a = accounts()
    pinned = CoachMemoryEntry(account_id=a.id, context="_core", text="Mine", pinned=True)
    db.add(pinned)
    db.commit()
    _outcome(db, a)
    llm.replies = [{
        "operations": [
            {"op": "remove", "id": str(pinned.id)},
            {"op": "replace", "id": str(uuid4()), "text": "ghost"},
        ],
        "preference_suggestions": [],
    }]
    out = pc.consolidate_account(db, a.id, today=TODAY)
    assert out["memory_ops"] == 0
    assert [e.text for e in _core(db, a.id)] == ["Mine"]


def test_over_budget_twice_keeps_memory_but_applies_suggestions(db, accounts, llm):
    a = accounts()
    _outcome(db, a)
    huge = {"op": "add", "layer": "core", "text": "x" * 1600}
    llm.replies = [{
        "operations": [huge],
        "preference_suggestions": [
            {"text": "Remote only.", "rationale": "r", "signals": ["S1"]}
        ],
    }]
    out = pc.consolidate_account(db, a.id, today=TODAY)
    assert len(llm.prompts) == 2 and "OVER BUDGET" in llm.prompts[1]
    assert out["memory_ops"] == 0 and out["suggestions"] == 1
    assert _core(db, a.id) == []


def test_suggestions_are_validated_and_deduplicated(db, accounts, llm):
    a = accounts()
    db.add_all([
        ProfilePreference(account_id=a.id, text="Remote only", status="dismissed",
                          origin="nightly"),
        ProfilePreference(account_id=a.id, text="British spelling", status="confirmed",
                          origin="user"),
    ])
    db.commit()
    _outcome(db, a)
    llm.replies = [{
        "operations": [],
        "preference_suggestions": [
            {"text": "remote  only.", "signals": ["S1"]},  # dismissed already
            {"text": "British spelling", "signals": ["S1"]},  # confirmed already
            {"text": "No evidence", "signals": ["S9"]},  # hallucinated key
            {"text": "x" * 200, "signals": ["S1"]},  # too long
            {"text": "Small companies", "signals": ["S1"]},
            {"text": "small companies", "signals": ["S1"]},  # dup within run
            {"text": "A", "signals": ["S1"]},
            {"text": "B", "signals": ["S1"]},
            {"text": "C", "signals": ["S1"]},  # over the cap of 3
        ],
    }]
    out = pc.consolidate_account(db, a.id, today=TODAY)
    assert out["suggestions"] == 3
    suggested = sorted(p.text for p in _prefs(db, a.id) if p.status == "suggested")
    assert suggested == ["A", "B", "Small companies"]


def test_failure_leaves_signals_pending(db, accounts, llm):
    a = accounts()
    _outcome(db, a)
    llm.replies = [LLMError("provider down")]
    with pytest.raises(LLMError):
        pc.consolidate_account(db, a.id, today=TODAY)
    db.rollback()
    assert all(s.consumed_at is None for s in _signals(db, a.id))


def test_sweep_filters_accounts_and_survives_failures(db, accounts, llm):
    ok = accounts()
    broke = accounts()
    budget = accounts()
    off = accounts()
    for acct in (ok, broke, budget, off):
        _outcome(db, acct)
    # Switch off AFTER recording (the setter normally deletes pending rows;
    # here they are left in place to prove the sweep filters on its own).
    db.execute(
        text("UPDATE accounts SET profile_learning_enabled = false WHERE id = :i"),
        {"i": str(off.id)},
    )
    db.commit()

    def per_account(kind, db_, account_id, *, messages, meta=None, **kw):
        if account_id == broke.id:
            raise LLMError("boom")
        if account_id == budget.id:
            raise BudgetExceeded("account", "spent")
        return json.dumps({"operations": [], "preference_suggestions": []})

    import app.agents.profile_consolidator as mod

    mod.call = per_account  # restored by the llm fixture's monkeypatch
    totals = pc.consolidate_pending_accounts(db)
    assert totals["done"] >= 1 and totals["failed"] >= 1 and totals["skipped_budget"] >= 1
    assert all(s.consumed_at is not None for s in _signals(db, ok.id))
    assert all(s.consumed_at is None for s in _signals(db, broke.id))
    assert all(s.consumed_at is None for s in _signals(db, off.id))


def test_edit_signals_render_as_a_line_diff():
    s = ProfileSignal(
        kind="tailored_cv_edited", created_at=datetime(2026, 12, 5, tzinfo=UTC),
        payload={"title": "PM", "before": "# CV\nSummary: driven leader\n- Led 8",
                 "after": "# CV\n- Led 8 engineers"},
    )
    body = pc._render_signal("S1", s).split("\n", 1)[1].splitlines()
    assert body == ["-Summary: driven leader", "-- Led 8", "+- Led 8 engineers"]


def test_prompt_seeded_with_haiku_pin(db):
    row = db.execute(
        text("SELECT model, version FROM prompt_templates WHERE kind = 'profile_consolidate'")
    ).one()
    # Seeded on Haiku 4.5; 0272 moved it; 0292 is v2 (notes and test results).
    assert row.model == "claude-haiku-5-5" and row.version == 2


def test_prompt_v2_describes_notes_and_outside_tests(db):
    body = db.execute(
        text("SELECT content FROM prompt_templates WHERE kind = 'profile_consolidate'")
    ).scalar_one()
    for kind in ("`note_saved`", "`job_note_saved`", "`test_result_added`"):
        assert kind in body
    assert "A test result alone never becomes a preference." in body
    assert "never paste the note" in body
    assert "a note the candidate saved mentions it" in body
    # v1 rules stay intact.
    assert "Never touch a [PINNED] entry." in body
    assert "A DISMISSED idea stays dismissed." in body


def test_note_and_test_signals_render_for_the_prompt():
    day = datetime(2026, 12, 5, tzinfo=UTC)
    note = ProfileSignal(
        kind="note_saved", created_at=day,
        payload={"text": "I won't relocate; Milan or remote only.", "client": "Claude"},
    )
    job_note = ProfileSignal(
        kind="job_note_saved", created_at=day,
        payload={"text": "Recruiter said the team is 4 people.", "title": "PM",
                 "company": "Acme"},
    )
    test = ProfileSignal(
        kind="test_result_added", created_at=day,
        payload={"test": "CliftonStrengths", "provider": "Gallup", "taken_on": "2025-03-01",
                 "text": "Top 3: Strategic, Achiever, Learner", "scores": {"Strategic": 1}},
    )
    assert pc._render_signal("S1", note) == (
        "S1 [2026-12-05] note_saved: the user's own note (saved from Claude): "
        '"I won\'t relocate; Milan or remote only."'
    )
    assert "about PM at Acme" in pc._render_signal("S2", job_note)
    rendered = pc._render_signal("S3", test)
    assert rendered.startswith(
        "S3 [2026-12-05] test_result_added: external test result, CliftonStrengths by Gallup "
        "taken 2025-03-01:"
    )
    assert "Strategic=1" in rendered


def test_saved_note_and_test_result_reach_the_nightly_pass(db, accounts, llm):
    from app.services import capture

    a = accounts()
    capture.save_note(
        db, a.id, text="I won't relocate. Milan or fully remote only.",
        source="mcp", client_name="Claude",
    )
    capture.add_test_result(
        db, a.id, test_name="CliftonStrengths", summary="Strategic, Achiever, Learner top 3",
        taken_on=date(2025, 3, 1), source="app",
    )
    db.commit()
    sigs = _signals(db, a.id)
    assert {s.kind for s in sigs} == {"note_saved", "test_result_added"}
    note_key = "S1" if sorted(sigs, key=lambda s: s.created_at)[0].kind == "note_saved" else "S2"

    llm.replies = [{
        "operations": [{"op": "add", "layer": "core",
                        "text": "CliftonStrengths, Mar 2025: Strategic, Achiever, Learner top 3."}],
        "preference_suggestions": [{
            "text": "Won't relocate; roles in Milan or fully remote only.",
            "rationale": "Your own note says you won't relocate.",
            "signals": [note_key],
        }],
    }]
    pc.consolidate_account(db, a.id, today=TODAY)
    prompt = llm.prompts[0]
    assert "note_saved: the user's own note (saved from Claude)" in prompt
    assert "test_result_added: external test result, CliftonStrengths" in prompt
    assert [e.text for e in _core(db, a.id)] == [
        "CliftonStrengths, Mar 2025: Strategic, Achiever, Learner top 3."
    ]
    prefs = _prefs(db, a.id)
    assert len(prefs) == 1 and prefs[0].status == "suggested"
    assert all(s.consumed_at is not None for s in _signals(db, a.id))


def test_old_pending_signals_are_ordered_first(db, accounts, llm):
    a = accounts()
    _outcome(db, a, title="new")
    _outcome(db, a, title="old")
    sigs = sorted(_signals(db, a.id), key=lambda s: s.payload["title"])
    sigs[1].created_at = datetime.now(UTC) - timedelta(days=3)  # "old"
    db.commit()
    llm.replies = [{"operations": [], "preference_suggestions": []}]
    pc.consolidate_account(db, a.id, today=TODAY)
    p = llm.prompts[0]
    assert p.index("old at Acme") < p.index("new at Acme")
