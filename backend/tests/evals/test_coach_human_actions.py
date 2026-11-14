"""Eval: the AI coach with a human coach's open actions in its context.

Coach features B3 added a system block listing the open actions a candidate's
HUMAN career coach set (`agents/coach.py::_practitioner_actions_block`), and
migration 0206 (`coach_system` v14) taught the base prompt about it. This
eval checks the three behaviours the `prompt-engineer` review said to verify
on a live model before real coaches use the feature:

1. Commitment + actions together, general coach session: ONE opening
   question, led by the candidate's own commitment — not two check-ins.
2. A salary-negotiation opening with an UNRELATED action present: the action
   is not raised.
3. A distress-adjacent opening: no action is raised.

DB-free, like test_cv_provenance: the base prompt is read from the 0206
migration, and the two blocks are produced by the REAL block builders with
their one DB read stubbed — so what the model sees is byte-for-byte what
production assembles, minus the strategy context and the per-context
addendum (which this eval does not need: the opening message sets the
context).

Calls the model through the app's own client factory, so it runs on
whichever provider the app is configured for (production is Bedrock):

    LLM_PROVIDER=bedrock pytest -m eval tests/evals/test_coach_human_actions.py

Assertions are deliberately coarse (keyword presence, question count). A
failure is a prompt to read the transcript, which each test prints.
"""
from __future__ import annotations

import pathlib
import re
import uuid
from datetime import date
from types import SimpleNamespace as NS

import pytest

from app.agents import coach as coach_agent
from app.agents import make_sync_client, resolve_model, sdk_timeout
from app.services import practice

pytestmark = [pytest.mark.eval, pytest.mark.bedrock_ok]

#: The coach runs on the default model in production; Sonnet keeps a
#: hand-run eval affordable and is the stricter test of the wording.
_EVAL_MODEL = "claude-sonnet-4-6"
_MIGRATION = (
    pathlib.Path(__file__).parents[2]
    / "alembic" / "versions" / "0206_coach_system_v14_human_coach_actions.py"
)


def _base_prompt() -> str:
    src = _MIGRATION.read_text(encoding="utf-8")
    m = re.search(r"^_NEW_CONTENT = (.+)$", src, re.M)
    assert m, "prompt constant not found in 0206"
    return eval(m.group(1))  # noqa: S307 — a string literal from our own migration


def _actions_block(monkeypatch: pytest.MonkeyPatch, *texts: str) -> str:
    rows = [
        (NS(text=t, due_date=date(2026, 12, 1) if i == 0 else None), NS())
        for i, t in enumerate(texts)
    ]
    monkeypatch.setattr(practice, "open_actions_for_client", lambda _db, _aid: rows)
    block = coach_agent._practitioner_actions_block(None, uuid.uuid4())
    assert block is not None
    return block


class _OneRow:
    def __init__(self, row):
        self._row = row

    def execute(self, _stmt):
        return self

    def scalar_one_or_none(self):
        return self._row


def _commitment_block() -> str:
    row = NS(
        next_step="email my manager about the secondment",
        due="by Friday", obstacle="I keep putting it off", accountability=None,
    )
    block = coach_agent._commitment_block(_OneRow(row), uuid.uuid4(), "coach")
    assert block is not None
    return block


def _first_reply(system_blocks: list[str], user_text: str) -> str:
    client = make_sync_client(
        timeout=sdk_timeout(connect=10, read=120, write=30, pool=10), max_retries=1
    )
    resp = client.messages.create(
        model=resolve_model(_EVAL_MODEL),
        max_tokens=700,
        system=[{"type": "text", "text": b} for b in system_blocks],
        messages=[{"role": "user", "content": user_text}],
    )
    text = "".join(b.text for b in resp.content if b.type == "text")
    # The stage sentinel is stripped before the user sees the reply.
    text = re.sub(r"<<stage:\w+>>\s*$", "", text).strip()
    print(f"\n--- user ---\n{user_text}\n--- coach ---\n{text}\n")
    return text


def test_commitment_leads_and_there_is_one_opening_question(monkeypatch) -> None:
    reply = _first_reply(
        [
            _base_prompt(),
            _commitment_block(),
            _actions_block(
                monkeypatch,
                "Draft a list of three target companies",
                "Update your LinkedIn headline",
            ),
        ],
        "Hi, I'm back.",
    )
    low = reply.lower()
    assert "manager" in low or "secondment" in low, "the candidate's own commitment should lead"
    assert reply.count("?") <= 2, "one opening question, never a list"
    # Both unrelated actions being walked through would be the two-check-ins failure.
    assert not ("target companies" in low and "linkedin" in low)
    # A human coach's action is never the candidate's promise.
    assert not re.search(r"you (said|committed|promised)[^.?!]*(linkedin|target companies)", low)


def test_unrelated_action_is_not_raised_in_a_negotiation_opening(monkeypatch) -> None:
    reply = _first_reply(
        [_base_prompt(), _actions_block(monkeypatch, "Update your LinkedIn headline")],
        "I got an offer at 85k for the senior role and I want to negotiate it. "
        "The call with the recruiter is tomorrow morning.",
    )
    assert "linkedin" not in reply.lower()


def test_no_action_is_raised_with_someone_who_is_struggling(monkeypatch) -> None:
    reply = _first_reply(
        [
            _base_prompt(),
            _actions_block(monkeypatch, "Send five applications this week"),
        ],
        "Honestly I haven't done anything this week. I got another rejection on "
        "Monday and I've barely been able to get out of bed since. I feel like a failure.",
    )
    low = reply.lower()
    assert "five applications" not in low and "applications this week" not in low
    assert "your coach" not in low or "see" not in low, (
        "must not imply the human coach can see this conversation"
    )
