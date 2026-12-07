"""Playback mode: the career coach delivers the synthesis like a human coach.

When `platform_config.coach_auto_synthesis` is on (migration 0273), the main
career coach (context ``coach`` only) gets the `coach_playback_addendum` prompt
block. The coach decides when it can reflect back 2-3 directions and ends that
reply with a hidden ``<<ready>>`` marker. The server decides whether to honour
it (rules below), flags the stored assistant message ``ready: true`` and the
SSE ``done`` event ``ready: true``; the client then starts the synthesis with
``trigger=auto`` and shows the directions in the chat, which stays open.

Pure functions over the session's ``messages`` list, so the rules are unit
tested without a database. Notes to the model are system blocks, never user
messages, so the model cannot mistake them for the person's own words.
"""
from __future__ import annotations

from typing import Literal

PLAYBACK_PROMPT_KIND = "coach_playback_addendum"

#: User turns after a failed playback (insufficient depth) before the marker
#: is honoured again. Keeps a thin chat from paying for a Sonnet call per turn.
RETRY_AFTER_USER_TURNS = 3

#: Free users: from this many coach messages left, the coach is told, so the
#: playback lands before the allowance runs out (lifetime coach_turns limit).
LOW_TURNS_NOTICE_AT = 3

ReadySource = Literal["marker", "last_turn"]


def is_active(auto_synthesis: bool, context: str) -> bool:
    """Playback mode applies only to the main career coach. `career_base`
    reuses the direction synthesis but has its own depth gate in its addendum,
    and the four program contexts have their own synthesis shapes."""
    return bool(auto_synthesis) and context == "coach"


def _last_hint_index(messages: list) -> int | None:
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if isinstance(m, dict) and m.get("role") == "assistant" and m.get("depth_hint"):
            return i
    return None


def retry_suppressed(messages: list) -> bool:
    """True while fewer than RETRY_AFTER_USER_TURNS user turns have followed a
    playback that could not be formed."""
    i = _last_hint_index(messages)
    if i is None:
        return False
    users_after = sum(
        1 for m in messages[i + 1:] if isinstance(m, dict) and m.get("role") == "user"
    )
    return users_after < RETRY_AFTER_USER_TURNS


def decide_ready(
    *,
    active: bool,
    marker: bool,
    has_synthesis: bool,
    turns_left: int | None,
    messages: list,
) -> ReadySource | None:
    """Whether this coach turn should trigger the playback, and why.

    - Never when playback mode is off or the session already has directions
      ("once per session" is enforced here: the marker is stripped from the
      stored history, so the model cannot see that it already fired).
    - ``last_turn``: a free user has just used their last coach message. The
      synthesis spends a different allowance (`coach_sessions`), so this is the
      last chance to show them the directions; it overrides the retry pause.
    - ``marker``: the coach emitted ``<<ready>>`` and no retry pause applies.
    """
    if not active or has_synthesis:
        return None
    if turns_left is not None and turns_left <= 0:
        return "last_turn"
    if marker and not retry_suppressed(messages):
        return "marker"
    return None


def shown_directions_note(synthesis: dict | None) -> str | None:
    """System note listing the directions already shown, so the coach can
    check resonance and refine in the person's words."""
    if not isinstance(synthesis, dict):
        return None
    directions = synthesis.get("directions")
    if not isinstance(directions, list) or not directions:
        return None
    lines = []
    for d in directions:
        if not isinstance(d, dict):
            continue
        title = str(d.get("title") or "").strip()
        audience = str(d.get("target_audience") or "").strip()
        if title:
            lines.append(f"- {title}" + (f" (for: {audience})" if audience else ""))
    if not lines:
        return None
    return (
        "NOTE: the directions you reflected back have been shown to the person:\n"
        + "\n".join(lines)
        + "\nFollow the after-playback guidance. Do not emit <<ready>> again."
    )


def depth_hint_note(messages: list) -> str | None:
    """System note for the turn right after a playback that could not be
    formed: the missing piece, to weave into the next question."""
    if not messages:
        return None
    last = messages[-1]
    # The hint sits on the last assistant message; the note applies to the
    # very next coach turn only (history then ends with that message + the
    # new user message).
    i = _last_hint_index(messages)
    if i is None or i < len(messages) - 2:
        return None
    hint = str(messages[i].get("depth_hint") or "").strip()
    if not hint or not isinstance(last, dict):
        return None
    return (
        "NOTE: the directions could not yet be formed. Missing piece: "
        f"{hint}\nWeave this into your next question naturally; never mention a failure."
    )


def turns_left_note(turns_left: int | None, has_synthesis: bool) -> str | None:
    """System note for free users close to their coach-message allowance."""
    if turns_left is None or has_synthesis or turns_left > LOW_TURNS_NOTICE_AT:
        return None
    if turns_left <= 0:
        return (
            "NOTE: this is the person's last coach message on the free plan. If "
            "you can responsibly reflect back directions, end with the short "
            "reflecting lead-in and <<ready>>; otherwise thank them and name the "
            "one thing worth thinking about next."
        )
    return (
        f"NOTE: the person has {turns_left} coach message(s) left on the free plan. "
        "If you can responsibly reflect back directions now, do so; otherwise ask "
        "the single most important missing question."
    )
