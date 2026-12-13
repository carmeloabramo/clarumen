"""Cost and consent controls on POST /coach/sessions/{id}/extract.

Pre-launch audit (2026-11-13): the endpoint had no rate limit, and the
extractor bypasses `agents.call()`, so there was no budget check and no
`LLMUsage` row either. A free account could loop it and spend without a
ceiling or a trace; it also kept sending the transcript to the model after
coach consent was withdrawn.

Two layers, the suite's house style for `api/coach.py` (see
`test_coach_distress_ordering.py` for why there is no TestClient here):

1. AST wiring — the gates exist and run before the model call.
2. Behaviour of the extractor's own budget gate and usage row, with the
   SDK client and DB stubbed.
"""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.agents import BudgetExceeded
from app.agents import coach_extractor as ce

_BACKEND = Path(__file__).resolve().parents[2]
_TREE = ast.parse((_BACKEND / "app" / "api" / "coach.py").read_text(encoding="utf-8"))


def _fn(name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(_TREE):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} not found in api/coach.py")


def _call_line(fn: ast.AST, *, name: str | None = None, attr: str | None = None) -> int | None:
    """Line of the first call to bare `name(...)` or `<x>.attr(...)` in fn."""
    lines = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if name and isinstance(f, ast.Name) and f.id == name:
            lines.append(node.lineno)
        if attr and isinstance(f, ast.Attribute) and f.attr == attr:
            lines.append(node.lineno)
    return min(lines) if lines else None


# ── wiring ───────────────────────────────────────────────────────────────────


def test_extract_gates_run_before_the_model_call() -> None:
    fn = _fn("extract_proposals")
    run = _call_line(fn, name="run_extractor")
    assert run is not None
    for label, line in {
        "coach consent": _call_line(fn, name="_require_coach_consent"),
        "per-minute rate limit": _call_line(fn, attr="check"),
        "hourly rate limit": _call_line(fn, attr="check_keyed"),
        "unchanged-session short-circuit": _call_line(fn, name="_extracted_since_last_change"),
    }.items():
        assert line is not None, f"extract_proposals lost its {label} gate"
        assert line < run, f"{label} must run before the extractor's model call"


def test_extract_uses_its_own_rate_bucket() -> None:
    """Not `heavy_llm`: the drawer-close trigger must never consume the
    allowance of the chat the user is having."""
    fn = _fn("extract_proposals")
    scopes = [
        n.args[0].value
        for n in ast.walk(fn)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "check_keyed"
        and n.args
        and isinstance(n.args[0], ast.Constant)
    ]
    assert scopes == ["coach_extract"]


def test_close_skips_model_processing_without_consent() -> None:
    """Close must stay possible after withdrawal (so no 403), but the
    compaction + commitment calls read the transcript and must not run."""
    fn = _fn("close_session")
    assert _call_line(fn, name="_require_coach_consent") is None
    consent_checks = [
        n.lineno
        for n in ast.walk(fn)
        if isinstance(n, ast.Attribute) and n.attr == "coach_consent_at"
    ]
    assert consent_checks, "close_session no longer looks at coach_consent_at"
    # Since 0229 both run inside wrap_up_session (agents/coach_wrapup.py).
    line = _call_line(fn, name="wrap_up_session")
    assert line is not None
    assert min(consent_checks) < line


# ── extractor: budget gate + usage row ───────────────────────────────────────


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None


class _FakeDb:
    """Answers the extractor's SELECTs in order: roles, achievements,
    positioning, master CVs, jobs, credentials, outside test results."""

    def __init__(self, session, role):
        self._session = session
        self._queue = [[role], [], [], [], [], [], []]

    def get(self, _model, _id):
        return self._session

    def execute(self, _stmt):
        return _Result(self._queue.pop(0))


@pytest.fixture
def harness(monkeypatch):
    aid = uuid4()
    session = SimpleNamespace(
        id=uuid4(),
        account_id=aid,
        messages=[
            {"role": "user", "content": "I led the migration."},
            {"role": "assistant", "content": "Tell me more."},
            {"role": "user", "content": "Cut costs by 30%."},
        ],
    )
    role = SimpleNamespace(
        id=uuid4(), title="Engineer", company="Acme", bullets=[], user_edited_at=None,
        start_date=None, end_date=None, summary="", location=None,
    )
    usage_rows: list[tuple] = []
    created: list[dict] = []

    class _Messages:
        def create(self, **kwargs):
            created.append(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(text='{"proposals": []}')],
                usage=SimpleNamespace(input_tokens=1200, output_tokens=40),
            )

    monkeypatch.setattr(ce, "llm_configured", lambda: True)
    monkeypatch.setattr(ce, "get_prompt", lambda _db, _kind: "system")
    monkeypatch.setattr(ce, "_build_user_prompt", lambda *a, **k: "prompt")
    monkeypatch.setattr(ce, "make_sync_client", lambda **k: SimpleNamespace(messages=_Messages()))
    monkeypatch.setattr(ce, "_record_usage", lambda *a, **k: usage_rows.append((a, k)))
    return SimpleNamespace(
        aid=aid, session=session, db=_FakeDb(session, role),
        usage_rows=usage_rows, created=created,
    )


def test_extractor_does_not_call_the_model_when_budget_is_spent(harness, monkeypatch) -> None:
    def refuse(_db, _aid):
        raise BudgetExceeded("account", "spent")

    monkeypatch.setattr(ce.budget, "check", refuse)
    assert ce.extract_proposals(harness.db, harness.aid, harness.session.id) == []
    assert harness.created == []
    assert harness.usage_rows == []


def test_extractor_records_a_usage_row(harness, monkeypatch) -> None:
    monkeypatch.setattr(ce.budget, "check", lambda _db, _aid: None)
    ce.extract_proposals(harness.db, harness.aid, harness.session.id)
    assert len(harness.created) == 1
    assert len(harness.usage_rows) == 1
    args, _kwargs = harness.usage_rows[0]
    account_id, agent, model, in_tok, out_tok, _latency, ok = args[:7]
    assert (account_id, agent, model) == (harness.aid, "coach_extractor", ce.EXTRACTOR_MODEL)
    assert (in_tok, out_tok, ok) == (1200, 40, True)


def test_extractor_records_a_failed_call(harness, monkeypatch) -> None:
    monkeypatch.setattr(ce.budget, "check", lambda _db, _aid: None)

    class _Boom:
        def create(self, **_kwargs):
            raise RuntimeError("bedrock down")

    monkeypatch.setattr(ce, "make_sync_client", lambda **k: SimpleNamespace(messages=_Boom()))
    assert ce.extract_proposals(harness.db, harness.aid, harness.session.id) == []
    assert len(harness.usage_rows) == 1
    assert harness.usage_rows[0][0][6] is False
