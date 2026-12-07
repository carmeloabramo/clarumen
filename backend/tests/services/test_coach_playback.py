"""Playback-mode rules (services/coach_playback.py) and the `<<ready>>` marker.

Pure functions plus the marker parser; no DB, no LLM.
"""
from __future__ import annotations

import pytest

from app.agents.coach import has_ready_marker, parse_stage_sentinel
from app.services import coach_playback as cp


def _u(text: str = "u") -> dict:
    return {"role": "user", "content": text}


def _a(text: str = "a", **extra: object) -> dict:
    return {"role": "assistant", "content": text, **extra}


# ── marker parsing ────────────────────────────────────────────────────


def test_marker_before_stage_line_is_stripped_and_detected() -> None:
    raw = "Let me reflect back what I'm hearing.\n<<ready>>\n<<stage:options>>"
    assert has_ready_marker(raw)
    assert parse_stage_sentinel(raw) == ("Let me reflect back what I'm hearing.", "options")


@pytest.mark.parametrize(
    "raw",
    [
        "Hi <<READY>> there\n<<stage:goal>>",
        "Hi << ready >> there\n<<stage:goal>>",
        "Hi <<ready>> there",
    ],
)
def test_misplaced_marker_never_reaches_the_user(raw: str) -> None:
    cleaned, _stage = parse_stage_sentinel(raw)
    assert "ready" not in cleaned.lower()
    assert cleaned == "Hi there"


def test_marker_after_the_stage_line_still_parses() -> None:
    """Order slip by the model: the stage must not leak and must still parse."""
    raw = "Let me reflect back.\n<<stage:options>>\n<<ready>>"
    assert has_ready_marker(raw)
    assert parse_stage_sentinel(raw) == ("Let me reflect back.", "options")


def test_reply_without_marker_is_unchanged() -> None:
    raw = "What energises you most?\n<<stage:reality>>"
    assert not has_ready_marker(raw)
    assert parse_stage_sentinel(raw) == ("What energises you most?", "reality")


# ── is_active ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("switch", "context", "expected"),
    [
        (True, "coach", True),
        (False, "coach", False),
        (True, "career_base", False),
        (True, "role_fit", False),
        (True, "promotion", False),
    ],
)
def test_active_only_for_the_career_coach(switch: bool, context: str, expected: bool) -> None:
    assert cp.is_active(switch, context) is expected


# ── decide_ready ──────────────────────────────────────────────────────


def _decide(**kw: object) -> str | None:
    args: dict = {
        "active": True,
        "marker": True,
        "has_synthesis": False,
        "turns_left": None,
        "messages": [_u(), _a(), _u()],
    }
    args.update(kw)
    return cp.decide_ready(**args)


def test_marker_triggers_playback() -> None:
    assert _decide() == "marker"


def test_no_marker_no_playback() -> None:
    assert _decide(marker=False) is None


def test_switch_off_ignores_marker_and_last_turn() -> None:
    assert _decide(active=False) is None
    assert _decide(active=False, turns_left=0) is None


def test_once_per_session() -> None:
    """The marker is stripped from history, so the model can't see it already
    fired: the server must refuse a second playback."""
    assert _decide(has_synthesis=True) is None
    assert _decide(has_synthesis=True, turns_left=0) is None


def test_last_free_message_forces_playback_without_marker() -> None:
    assert _decide(marker=False, turns_left=0) == "last_turn"


def test_messages_left_do_not_force_playback() -> None:
    assert _decide(marker=False, turns_left=1) is None


def test_failed_playback_pauses_the_marker_for_three_user_turns() -> None:
    history = [_u(), _a(depth_hint="Tell me about a week that felt right."), _u()]
    assert _decide(messages=history) is None
    history += [_a(), _u()]
    assert _decide(messages=history) is None
    history += [_a(), _u()]
    assert _decide(messages=history) == "marker"


def test_last_turn_overrides_the_retry_pause() -> None:
    history = [_u(), _a(depth_hint="hint"), _u()]
    assert _decide(messages=history, marker=False, turns_left=0) == "last_turn"


# ── notes ─────────────────────────────────────────────────────────────


def test_shown_directions_note_lists_titles_and_audiences() -> None:
    note = cp.shown_directions_note(
        {
            "directions": [
                {"title": "Platform PM", "target_audience": "Head of Product, scale-up"},
                {"title": "Developer advocate"},
                "garbage",
            ]
        }
    )
    assert note is not None
    assert "- Platform PM (for: Head of Product, scale-up)" in note
    assert "- Developer advocate" in note
    assert "<<ready>>" in note  # tells the model not to fire again


@pytest.mark.parametrize("synthesis", [None, {}, {"directions": []}, {"error": "x"}])
def test_shown_directions_note_absent_without_directions(synthesis: dict | None) -> None:
    assert cp.shown_directions_note(synthesis) is None


def test_depth_hint_note_only_on_the_next_turn() -> None:
    history = [_u(), _a(depth_hint="Name the trade-off you'd accept."), _u()]
    note = cp.depth_hint_note(history)
    assert note is not None and "Name the trade-off you'd accept." in note
    assert "failure" in note  # instructs: never mention a failure
    assert cp.depth_hint_note(history + [_a(), _u()]) is None
    assert cp.depth_hint_note([_u(), _a(), _u()]) is None
    assert cp.depth_hint_note([]) is None


@pytest.mark.parametrize(
    ("turns_left", "has_synthesis", "present"),
    [
        (None, False, False),  # paid / exempt
        (10, False, False),
        (cp.LOW_TURNS_NOTICE_AT, False, True),
        (1, False, True),
        (0, False, True),
        (1, True, False),  # directions already shown
    ],
)
def test_turns_left_note(turns_left: int | None, has_synthesis: bool, present: bool) -> None:
    assert (cp.turns_left_note(turns_left, has_synthesis) is not None) is present


def test_last_turn_note_asks_for_the_marker() -> None:
    note = cp.turns_left_note(0, False)
    assert note is not None and "<<ready>>" in note
