"""Summary calls end their system prompt with the summary-mode note, on both
the sync and the streaming path, after the context's chat system (addendum
included). Without it Sonnet 5.5 followed the chat rules over the summary
prompt (Model lab batch 3781192d, 2026-12-09)."""
from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

import app.agents.coach as coach

_CHAT_SYSTEM = [
    {"type": "text", "text": "<coach_system>"},
    {"type": "text", "text": "<offer addendum>"},
]


@pytest.fixture
def stubs(monkeypatch):
    monkeypatch.setattr(coach, "check_distress", lambda text, db=None, **_kw: False)
    seen: dict = {}

    def fake_build_system(db, account_id, context="coach", **_kw):
        seen["context"] = context
        return list(_CHAT_SYSTEM)

    monkeypatch.setattr(coach, "_build_system", fake_build_system)
    monkeypatch.setattr(coach, "_synthesis_trigger_message", lambda db, aid, kind: "trigger")
    return seen


def _assert_note_last(system: list[dict]) -> None:
    assert system[:2] == _CHAT_SYSTEM
    assert system[-1] == {"type": "text", "text": coach.SYNTHESIS_MODE_NOTE}
    assert len(system) == 3


def test_sync_summary_ends_with_the_note(monkeypatch, stubs) -> None:
    captured: dict = {}

    def fake_call(*_a, **kw):
        captured.update(kw)
        return '{"kind": "offer_decision"}'

    monkeypatch.setattr(coach, "call", fake_call)
    out = coach.coach_synthesize(
        db=object(), account_id=uuid4(),
        messages=[{"role": "user", "content": "x"}], context="offer_decision",
    )
    assert out == {"kind": "offer_decision"}
    assert stubs["context"] == "offer_decision"
    _assert_note_last(captured["system_blocks"])
    assert captured["messages"][-1] == {"role": "user", "content": "trigger"}


def test_streaming_summary_ends_with_the_note(monkeypatch, stubs) -> None:
    captured: dict = {}

    async def fake_stream(*_a, **kw):
        captured.update(kw)
        yield '{"kind": "offer_decision"}'

    monkeypatch.setattr(coach, "call_stream", fake_stream)

    async def drain() -> list:
        return [x async for x in coach.coach_synthesize_stream(
            db=object(), account_id=uuid4(),
            messages=[{"role": "user", "content": "x"}], context="offer_decision",
        )]

    out = asyncio.run(drain())
    assert out[-1][1] == {"kind": "offer_decision"}
    _assert_note_last(captured["system_blocks"])


def test_chat_turns_do_not_carry_the_note() -> None:
    import inspect

    src = inspect.getsource(coach._build_system)
    assert "SYNTHESIS_MODE_NOTE" not in src
