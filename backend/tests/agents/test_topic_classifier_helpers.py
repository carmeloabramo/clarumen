"""Unit tests for the pure helpers in app.agents.topic_classifier.

`_format_with_prior` is the new (migration 0134 / v4) shape-shifter: it
takes the user's message plus an optional prior assistant turn and produces
the labeled `Coach (previous turn): … / User (this turn): …` string Haiku
sees. The structural fix that closed the 2026-05-31 false-positive
incident — without context, Haiku couldn't tell whether "building and
learning" was a career fragment or a hobby.

No API calls; pure-function coverage. Mocked-client integration test for
the `classify()` wire-up sits at the bottom and asserts the labels make
it into the outbound `messages[0].content`.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.agents.topic_classifier import (
    _PRIOR_TURN_LIMIT,
    _USER_TURN_LIMIT,
    _format_with_prior,
    classify,
)

# ── _format_with_prior — pure shape ────────────────────────────────────────


def test_no_prior_returns_user_text_alone() -> None:
    """Backwards-compat: callers that don't pass a prior turn (first turn
    of a session, eval-suite cases) get the legacy single-turn shape."""
    assert _format_with_prior(None, "hello") == "hello"
    assert _format_with_prior("", "hello") == "hello"
    assert _format_with_prior("   ", "hello") == "hello"


def test_prior_present_produces_labeled_pair() -> None:
    """The exact shape Haiku sees when the coach has spoken before."""
    out = _format_with_prior(
        "What energizes you in your work?", "building and learning"
    )
    assert "Coach (previous turn): What energizes you in your work?" in out
    assert "User (this turn): building and learning" in out
    # Order matters — coach first, user second — so the model reads the
    # question before the answer.
    assert out.index("Coach (previous turn)") < out.index("User (this turn)")


def test_prior_strips_surrounding_whitespace() -> None:
    out = _format_with_prior("  question?  \n", "answer")
    assert "Coach (previous turn): question?" in out
    assert "  question?" not in out  # leading whitespace gone


def test_long_prior_is_head_tail_sampled() -> None:
    """A pathologically long prior turn (>_PRIOR_TURN_LIMIT chars) still
    fits into the budget — the same anti-attack sampling as the user side."""
    long_prior = "x" * (_PRIOR_TURN_LIMIT * 3)
    out = _format_with_prior(long_prior, "short reply")
    assert "[...truncated...]" in out
    assert "User (this turn): short reply" in out


def test_long_user_is_head_tail_sampled_when_prior_present() -> None:
    long_user = "y" * (_USER_TURN_LIMIT * 2)
    out = _format_with_prior("question?", long_user)
    assert "[...truncated...]" in out
    assert "Coach (previous turn): question?" in out


# ── classify() integration — labels reach the outbound message ─────────────


def _fake_haiku_response(json_str: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = json_str
    msg = MagicMock()
    msg.content = [block]
    return msg


@patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test-placeholder"})
@patch("app.agents.topic_classifier.make_sync_client")
def test_classify_passes_labeled_pair_to_haiku(anthropic_cls: MagicMock) -> None:
    """The api/coach.py change is load-bearing only if classify() actually
    forwards the prior turn into the outbound Haiku call. This guards the
    wire-up: when prior_assistant_turn is set, the user-role message
    Haiku receives carries BOTH labels."""
    client = MagicMock()
    anthropic_cls.return_value = client
    client.messages.create.return_value = _fake_haiku_response('{"on_topic": true}')

    classify(
        "building and learning",
        prior_assistant_turn="What energizes you in your work?",
    )

    sent = client.messages.create.call_args.kwargs["messages"]
    assert len(sent) == 1
    assert sent[0]["role"] == "user"
    content = sent[0]["content"]
    assert "Coach (previous turn): What energizes you in your work?" in content
    assert "User (this turn): building and learning" in content


@patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-test-placeholder"})
@patch("app.agents.topic_classifier.make_sync_client")
def test_classify_without_prior_sends_unlabeled_text(anthropic_cls: MagicMock) -> None:
    """First-turn path: no prior, no labels — preserves the pre-v4 shape
    so existing eval cases (which don't pass a prior) keep their semantics."""
    client = MagicMock()
    anthropic_cls.return_value = client
    client.messages.create.return_value = _fake_haiku_response('{"on_topic": true}')

    classify("how do I prepare for an interview?")

    sent = client.messages.create.call_args.kwargs["messages"]
    assert sent[0]["content"] == "how do I prepare for an interview?"
    assert "Coach (previous turn):" not in sent[0]["content"]
