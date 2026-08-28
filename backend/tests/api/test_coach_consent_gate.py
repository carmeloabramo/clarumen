"""Guards on the GDPR Art. 9(2)(a) consent gate for the coach (migration 0200).

Why this file exists at all: until 2026-08-28 the coach ran with no Art. 9
condition. Three passes of legal analysis argued the distress classifier was
acceptable because it stores nothing — true of its output, false of the
transcript it reads, which `coach_sessions.messages` kept for the life of the
account. The gate covers both. See the 2026-08-28 ADR in docs/13-decisions.md.

Two layers, matching `test_coach_session_list.py`:

1. Behavioural tests on the helper — the 403 contract the frontend routes on.

2. AST wiring tests pinning the invariants that would regress silently:

   - the three WRITE paths call the gate (create, message, synthesize);
   - the READ paths do NOT (withdrawal must not remove access to your own
     history — Art. 15 — and this is the asymmetry most likely to be
     "tidied up" by someone adding the gate to a shared dependency).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.coach import _require_coach_consent
from app.models.account import Account

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_TREE = ast.parse((_BACKEND / "app" / "api" / "coach.py").read_text(encoding="utf-8"))

#: Write paths that create new coach processing. Every one must be gated.
_GATED = {"create_session", "send_message", "synthesize_session"}

#: Read paths. Gating any of these would mean withdrawing consent also
#: withdraws access to your own data, which is not what withdrawal means.
_UNGATED_READS = {
    "get_current_session",
    "get_session",
    "list_sessions",
    "latest_closed_synthesis",
    "get_coach_memory",
}


def _functions() -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    return {
        n.name: n
        for n in ast.walk(_COACH_API_TREE)
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
    }


def _calls_gate(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "_require_coach_consent"
        for n in ast.walk(fn)
    )


# ── behaviour ────────────────────────────────────────────────────────────────


def test_gate_rejects_account_without_consent() -> None:
    with pytest.raises(HTTPException) as exc:
        _require_coach_consent(Account(email="no-consent@example.test"))
    assert exc.value.status_code == 403
    # 403 not 402: the frontend routes a lawful-basis refusal to the consent
    # prompt and a billing refusal to the upgrade surface. Collapsing them
    # would send un-consented users to a paywall.
    assert exc.value.detail["code"] == "coach_consent_required"


def test_gate_allows_account_with_consent() -> None:
    from datetime import UTC, datetime

    account = Account(email="consented@example.test", coach_consent_at=datetime.now(UTC))
    _require_coach_consent(account)  # must not raise


# ── wiring ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(_GATED))
def test_write_paths_are_gated(name: str) -> None:
    fn = _functions().get(name)
    assert fn is not None, f"{name} vanished from coach.py — update this test deliberately"
    assert _calls_gate(fn), (
        f"{name} creates coach processing without an Art. 9 consent check. "
        "Every write path needs one; see migration 0200."
    )


@pytest.mark.parametrize("name", sorted(_UNGATED_READS))
def test_read_paths_are_not_gated(name: str) -> None:
    fn = _functions().get(name)
    assert fn is not None, f"{name} vanished from coach.py — update this test deliberately"
    assert not _calls_gate(fn), (
        f"{name} is a read path and must NOT require coach consent. Withdrawing "
        "consent stops future processing; it does not remove the user's access "
        "to their own history (Art. 15). See _require_coach_consent's docstring."
    )
