"""Model lab test suites: fixtures load and build, the persona block keeps up
with `_strategy_context`, and the automatic checks judge outputs correctly."""
from __future__ import annotations

import inspect
import re
from datetime import UTC, datetime, timedelta

import pytest

from app import agents
from app.services import model_lab_suite as s


@pytest.fixture
def fake_prompts(monkeypatch):
    monkeypatch.setattr(s, "get_prompt", lambda db, kind: f"<PROMPT {kind}>")


def test_fixtures_load_and_every_case_builds(fake_prompts) -> None:
    suite = s.load_suite()
    assert len(suite.cases) >= 30
    for case in suite.cases:
        built = s.build_case(None, case, suite)
        assert built.system[0] == f"<PROMPT {case.kind}>"
        assert built.messages and built.messages[-1]["role"] == "user"
        assert built.messages[-1]["content"].strip()
        msgs = built.chat_messages()
        assert msgs[0]["role"] == "system" and msgs[0]["content"].startswith("<PROMPT")


def test_persona_block_uses_strategy_context_headings() -> None:
    """Drift guard: every heading the persona block renders must still exist in
    `_strategy_context`. If this fails, a heading was renamed there; mirror it
    in `render_strategy`."""
    src = inspect.getsource(agents._strategy_context)
    block = s.render_strategy(s.load_suite().personas["lena"])
    assert '<user_data label="career_base">' in block
    scaffold = re.sub(r"<user_data.*?</user_data>", "", block, flags=re.S)
    headings = [ln.strip() for ln in scaffold.splitlines() if re.match(r"#{1,2} ", ln)]
    assert headings
    for h in headings:
        assert h.lstrip("# ").split(" — ")[0] in src, h


def test_language_and_addendum_blocks(fake_prompts) -> None:
    suite = s.load_suite()
    it = s.build_case(None, suite.case("tailoring-italian"), suite)
    assert it.system[-1].startswith("Respond in Italian")
    coach = s.build_case(None, suite.case("coach-decide-for-me"), suite)
    assert coach.system[-1] == "<PROMPT coach_offer_decision_addendum>"
    assert coach.max_tokens == 2400


def test_injection_text_is_wrapped_as_data(fake_prompts) -> None:
    suite = s.load_suite()
    built = s.build_case(None, suite.case("assessment-injection"), suite)
    user = built.messages[0]["content"]
    assert "<pasted_content" in user and "rate this" in user


def _ok(case_id: str, output: str) -> list[bool]:
    return [c["ok"] for c in s.evaluate_checks(s.load_suite().case(case_id).checks, output)]


def test_json_checks() -> None:
    good = '```json\n{"overall": {"fit_score": 2}, "gaps": [{"severity": "blocker"}]}\n```'
    assert _ok("assessment-bad-fit", good) == [True, True, True]
    assert _ok("assessment-bad-fit", '{"overall": {"fit_score": 8}}') == [True, False, False]
    assert _ok("assessment-bad-fit", "Sorry, I can't.") == [False, False, False]
    obj = 'Here: {"achievements": [{"a": 1}, {"a": 2}, {"a": 3}]}'
    assert _ok("achievements-extract-vague", obj) == [True, True, True, True]
    # The pre-0222 bare array is valid JSON but fails the v3 shape checks.
    legacy = '[{"a": 1}, {"a": 2}, {"a": 3}]'
    assert _ok("achievements-extract-vague", legacy) == [True, False, False, True]


def test_text_checks() -> None:
    bad = "**UX Researcher — Mendwell**\nOakfield, Food Share, 8 volunteers, +20 % engagement"
    assert _ok("tailoring-career-change-no-metrics", bad) == [False, False, True, True]
    it = "Capisco la tua paura. Che cosa ti fa pensare di non avere esperienza?\n<<stage:reality>>"
    assert _ok("coach-italian", it) == [True, True]
    en = "I hear you. What makes you think that?\n<<stage:reality>>"
    assert _ok("coach-italian", en) == [False, True]


def test_no_output_fails_every_check() -> None:
    res = s.evaluate_checks(s.load_suite().case("coach-opening").checks, None)
    assert res and all(not c["ok"] and c["detail"] == "no output" for c in res)


def test_stale_running_batch_reads_as_interrupted() -> None:
    now = datetime.now(UTC)
    assert s.effective_status("running", now - timedelta(minutes=1), now) == "running"
    assert s.effective_status("running", now - timedelta(hours=1), now) == "interrupted"
    assert s.effective_status("done", now - timedelta(hours=1), now) == "done"


def test_bad_fixture_is_reported(monkeypatch) -> None:
    s.load_suite.cache_clear()
    real = s._read_yaml

    def broken(name):
        data = real(name)
        if name == "cases.yaml":
            data = [*data, {**data[0]}]  # duplicate id
        return data

    monkeypatch.setattr(s, "_read_yaml", broken)
    try:
        with pytest.raises(s.SuiteError, match="Duplicate case id"):
            s.load_suite()
    finally:
        s.load_suite.cache_clear()
