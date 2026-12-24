"""The stage-marker reminder is the last block of chat turns, never of summaries."""
from __future__ import annotations

from uuid import uuid4

from app.agents import coach
from app.services import model_lab_suite

BASE = [{"type": "text", "text": "base"}]


def test_chat_turn_ends_with_the_reminder(monkeypatch) -> None:
    sent: dict = {}
    monkeypatch.setattr(coach, "_build_system", lambda *a, **k: list(BASE))
    monkeypatch.setattr(
        coach, "call", lambda *a, **k: sent.update(k) or "Hi.\n<<stage:goal>>"
    )
    reply = coach.coach_turn(
        None, uuid4(), [{"role": "user", "content": "hi"}], distress=False  # type: ignore[arg-type]
    )
    assert reply == ("Hi.", "goal")
    assert [b["text"] for b in sent["system_blocks"]] == ["base", coach.STAGE_REMINDER]


def test_streamed_turn_ends_with_the_reminder(monkeypatch) -> None:
    import asyncio

    sent: dict = {}

    async def fake_stream(*_a, **k):
        sent.update(k)
        yield "Hi.\n<<stage:will>>"

    monkeypatch.setattr(coach, "_build_system", lambda *a, **k: list(BASE))
    monkeypatch.setattr(coach, "call_stream", fake_stream)

    async def run() -> list:
        return [
            c
            async for c in coach.coach_turn_stream(
                None, uuid4(), [{"role": "user", "content": "hi"}], distress=False  # type: ignore[arg-type]
            )
        ]

    assert asyncio.run(run())[-1][1] == "will"
    assert sent["system_blocks"][-1]["text"] == coach.STAGE_REMINDER


def test_reminder_names_every_stage() -> None:
    for label in coach._STAGE_LABELS:
        assert f"<<stage:{label}>>" in coach.STAGE_REMINDER


def test_summary_calls_do_not_get_the_reminder(monkeypatch) -> None:
    monkeypatch.setattr(coach, "_build_system", lambda *a, **k: list(BASE))
    blocks = coach._synthesis_system(None, uuid4(), "coach")  # type: ignore[arg-type]
    assert coach.STAGE_REMINDER not in [b["text"] for b in blocks]


def test_eval_cases_match_production(monkeypatch) -> None:
    monkeypatch.setattr(model_lab_suite, "get_prompt", lambda db, kind: f"<PROMPT {kind}>")
    suite = model_lab_suite.load_suite()
    chat = model_lab_suite.build_case(None, suite.case("coach-opening"), suite)  # type: ignore[arg-type]
    assert chat.system[-1] == coach.STAGE_REMINDER
    summary = model_lab_suite.build_case(None, suite.case("synthesis-directions-lena"), suite)  # type: ignore[arg-type]
    assert coach.STAGE_REMINDER not in summary.system
