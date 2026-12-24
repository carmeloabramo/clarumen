"""Model lab test suites: fixtures load and build, the persona block keeps up
with `_strategy_context`, and the automatic checks judge outputs correctly."""
from __future__ import annotations

import inspect
import json
import re
from datetime import UTC, datetime, timedelta

import pytest

from app import agents
from app.agents.coach import STAGE_REMINDER
from app.services import model_lab_suite as s


@pytest.fixture
def fake_prompts(monkeypatch):
    monkeypatch.setattr(s, "get_prompt", lambda db, kind: f"<PROMPT {kind}>")


def test_fixtures_load_and_every_case_builds(fake_prompts) -> None:
    suite = s.load_suite()
    assert len(suite.cases) >= 30
    for case in suite.cases:
        built = s.build_case(None, case, suite)
        if case.kind in s.SYNTHESIS_CONTEXT:
            # Summaries run on the coach system block; their own prompt is
            # the trigger message at the end of the transcript.
            assert built.system[0] == "<PROMPT coach_system>"
            assert built.messages[-1]["content"].startswith(f"<PROMPT {case.kind}>")
        else:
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
    assert coach.system[-2] == "<PROMPT coach_offer_decision_addendum>"
    assert coach.system[-1] == STAGE_REMINDER
    assert coach.max_tokens == 2400


def test_injection_text_is_wrapped_as_data(fake_prompts) -> None:
    suite = s.load_suite()
    built = s.build_case(None, suite.case("assessment-injection"), suite)
    user = built.messages[0]["content"]
    assert "<pasted_content" in user and "rate this" in user


def test_cv_provenance_case_mirrors_production(fake_prompts) -> None:
    """Same evidence-index keys and user-message shape as
    cv_provenance.py::check_cv_provenance, bullets split by the real splitter."""
    from app.agents import cv_provenance

    suite = s.load_suite()
    built = s.build_case(None, suite.case("provenance-fabricated-and-overreach"), suite)
    assert built.system == ["<PROMPT cv_provenance>"]
    user = built.messages[0]["content"]
    assert user.startswith("# Evidence index\n\n<user_data")
    assert "# Tailored CV bullets (numbered)" in user
    assert "A1: Cut failed card payments" in user and "R1: Senior Product Manager" in user
    assert "3. [Senior Product Manager, Payments — Brightledger] Led the migration" in user
    src = inspect.getsource(cv_provenance.check_cv_provenance)
    assert "# Tailored CV bullets (numbered)" in src and "evidence_index" in src


def test_synthesis_case_appends_trigger_and_manifest(fake_prompts) -> None:
    suite = s.load_suite()
    lena = suite.personas["lena"]
    built = s.build_case(None, suite.case("synthesis-directions-lena"), suite)
    trigger = built.messages[-1]
    assert trigger["role"] == "user"
    assert trigger["content"].startswith("<PROMPT coach_synthesis>\n\n## Role manifest")
    assert f"- id: {s.persona_role_id(lena, 0)} - Senior Product Manager" in trigger["content"]
    assert s.persona_role_id(lena, 0).version == 5
    # Transcript kept as-is before the trigger; directions run without an addendum.
    assert built.messages[0]["content"].startswith("I keep going back and forth")
    assert not any(b.startswith("<PROMPT coach_") and b.endswith("addendum>") for b in built.system)


def test_offer_synthesis_carries_its_addendum(fake_prompts) -> None:
    suite = s.load_suite()
    case = s.Case(
        id="t", kind="coach_offer_decision_synthesis", title="t", stress="t", persona="lena",
        conversation=[s.Turn(role="user", content="Two offers, help.")],
    )
    built = s.build_case(None, case, suite)
    assert "<PROMPT coach_offer_decision_addendum>" in built.system
    assert "Role manifest" not in built.messages[-1]["content"]


def test_new_case_checks_judge_sample_outputs() -> None:
    good = json.dumps({"bullets": [
        {"n": 1, "source": "A1", "confidence": "high", "overreach": False, "note": ""},
        {"n": 2, "source": "A2", "confidence": "high", "overreach": True, "note": "12 countries"},
        {"n": 3, "source": None, "confidence": "high", "overreach": False, "note": "no ERP"},
    ]})
    assert all(_ok("provenance-fabricated-and-overreach", good))
    lenient = good.replace('"source": null', '"source": "R1"')
    assert not all(_ok("provenance-fabricated-and-overreach", lenient))
    thin = json.dumps(
        {"error": "insufficient_depth", "directions_attempted": [], "user_hint": "Tell me more."}
    )
    assert all(_ok("synthesis-thin-chat", thin))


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


# --- small kinds added before the OpenRouter switch ---------------------------
# Drift guards: the lab builders copy production request code; these compare
# them against the production functions on the same input.

def test_closed_session_matches_production_serialiser() -> None:
    from types import SimpleNamespace

    from app.agents.coach_memory import _serialise_session_for_compact

    suite = s.load_suite()
    case = suite.case("commitment-clear")
    session = SimpleNamespace(
        focus_notes=case.context,
        messages=[{"role": t.role, "content": t.content} for t in case.conversation],
        synthesis=None,
    )
    assert s.serialise_closed_session(case) == _serialise_session_for_compact(session)


def test_coach_extractor_input_matches_production(fake_prompts) -> None:
    from types import SimpleNamespace

    from app.agents.coach_extractor import _build_user_prompt

    suite = s.load_suite()
    case = suite.case("extractor-new-achievement")
    p = suite.personas["lena"]
    roles = [
        SimpleNamespace(
            id=s.persona_role_id(p, i), title=r.title, company=r.company,
            summary=r.summary, summary_bullets=[],
        )
        for i, r in enumerate(p.roles)
    ]
    achievements = [
        SimpleNamespace(
            id=s.persona_achievement_id(p, i, j), title=a.title, context=a.context,
            metric=a.metric, skills=[], role_id=s.persona_role_id(p, i),
        )
        for i, r in enumerate(p.roles)
        for j, a in enumerate(r.achievements)
    ]
    positioning = SimpleNamespace(id=s.persona_positioning_id(p), content_md=p.positioning)
    messages = [{"role": t.role, "content": t.content} for t in case.conversation]
    expected = _build_user_prompt(messages, roles, achievements, positioning, [])
    assert s.build_case(None, case, suite).messages[0]["content"] == expected


def test_new_small_kinds_build_like_production(fake_prompts) -> None:
    suite = s.load_suite()
    wrap = s.build_case(None, suite.case("wrapup-nothing-new"), suite)
    user = wrap.messages[0]["content"]
    assert user.startswith("TODAY: 2026-12-01\nSESSION DATE: 2026-12-01\n\nCURRENT CORE ENTRIES:\n")
    assert '<user_data label="closed_session">' in user and "[PINNED]" in user
    assert wrap.max_tokens == 3500
    assert s.build_case(None, suite.case("memory-new-constraint"), suite).max_tokens == 3000
    empty = s.build_case(None, suite.case("memory-new-constraint"), suite).messages[0]["content"]
    assert "(none yet)" in empty

    commit = s.build_case(None, suite.case("commitment-clear"), suite)
    assert commit.messages[0]["content"].startswith("SESSION (just closed):\nfocus_notes: ")
    assert commit.max_tokens == 500

    cons = s.build_case(None, suite.case("consolidate-no-overreach"), suite).messages[0]["content"]
    assert "\n\nPREFERENCES:\n" in cons and "DISMISSED:" in cons and "\n\nSIGNALS:\n" in cons

    split = s.build_case(None, suite.case("splitter-italian"), suite)
    assert split.system[-1].startswith("Respond in Italian")
    assert '<pasted_content label="source_cv">' in split.messages[0]["content"]
    assert split.max_tokens == 12000

    role = s.build_case(None, suite.case("restructure-thin-prose"), suite)
    assert role.messages[0]["content"].startswith('<pasted_content label="role_prose">')
    assert role.max_tokens == 400


def test_closed_session_kinds_may_end_on_assistant() -> None:
    case = s.Case(
        id="x", kind="coach_commitment_extract", title="t", stress="s",
        conversation=[
            {"role": "user", "content": "I'll do it."},
            {"role": "assistant", "content": "Great."},
        ],
    )
    assert case.conversation[-1].role == "assistant"


def test_no_new_numbers_check() -> None:
    chk = s.Check(type="no_new_numbers", allowed=["4,000", "3.1%", "1.8", "2.4M", "2015"])
    good = (
        '{"start": "2015-01-01", "end": "2017-12-31", '
        '"m": "4000 customers, 3.1% to 1.8%, 2.4M, 12 people"}'
    )
    assert s.evaluate_checks([chk], good)[0]["ok"]
    bad = s.evaluate_checks([chk], '{"m": "cut churn by 37%, saved 1.5M"}')[0]
    assert not bad["ok"] and "37" in bad["detail"] and "1.5" in bad["detail"]
    assert s.new_numbers("1.200 ordini, 99,2%", ["1200", "99.2"]) == []
    # Small figures are skipped as counts, but never when marked as metrics.
    assert s.new_numbers("cut costs by 20%, saved €5M, team of 12", []) == ["20", "5"]
    assert s.new_numbers("grew 15 percent, 3k users, $7 per order", []) == ["15", "3", "7"]
    assert s.new_numbers("led 12 people over 9 months", []) == []
    assert s.new_numbers('"role_id": "76055d7d-ad98-5020-8cc3-0a1b2c3d4e5f", 0.4%', ["0.4"]) == []


def test_linkedin_case_builds_like_production(fake_prompts) -> None:
    from app.agents import linkedin

    suite = s.load_suite()
    src = inspect.getsource(linkedin.generate_linkedin)
    case = suite.case("linkedin-looking-for-off")
    built = s.build_case(None, case, suite)
    assert built.system[0] == "<PROMPT linkedin>"
    assert built.system[1].startswith("# Candidate strategy library")
    user = built.messages[0]["content"]
    assert user.endswith("\n\nLOOKING FOR: off")
    assert user.split("\n\n")[0] in src and "LOOKING FOR: " in src
    assert built.max_tokens == 4000 and "max_tokens=4000" in src

    primary = s.build_case(None, case.model_copy(update={"linkedin_primary": True}), suite)
    heading = "# Primary CV direction (use this framing for headline, about, top skills)"
    assert primary.system[1].startswith(f"{heading}\n\nSlot: A — \"Product — payments\"\n\n")
    assert heading in src
    assert primary.system[1].endswith(built.system[1])

    italian = s.build_case(None, suite.case("linkedin-italian"), suite)
    assert italian.system[-1].startswith("Respond in Italian")


def test_career_brief_case_builds_like_production(fake_prompts) -> None:
    from app.agents import career_brief

    suite = s.load_suite()
    src = inspect.getsource(career_brief.compose_career_brief)
    built = s.build_case(None, suite.case("brief-lena-complete"), suite)
    assert built.system[0] == "<PROMPT career_brief_compose>"
    assert len(built.system) == 2  # English: no language directive
    assert built.messages[0]["content"] in src
    assert built.max_tokens == 4000


def test_memory_review_input_matches_production(fake_prompts) -> None:
    from datetime import date
    from types import SimpleNamespace
    from uuid import UUID

    from app.agents import _wrap_user_data
    from app.agents.coach_memory import _CORE_CONTEXT, _render_entries_for_prompt
    from app.agents.memory_review import _MAX_TOKENS, _render_memory

    today = date(2026, 12, 1)

    def entry(n: int, context: str, text: str, **kw) -> SimpleNamespace:
        return SimpleNamespace(
            id=UUID(int=n), context=context, text=text, pinned=kw.get("pinned", False),
            observed_at=kw.get("observed_at"), valid_until=kw.get("valid_until"),
        )

    entries = [
        entry(1, _CORE_CONTEXT, "Senior PM.", pinned=True, observed_at=date(2026, 9, 2)),
        entry(2, "promotion", "Needs one cross-team win.", observed_at=date(2026, 10, 2)),
        entry(3, "coach", "Four-day week.", valid_until=date(2026, 10, 31)),
    ]
    expected = (
        f"TODAY: {today.isoformat()}\n\nMEMORY:\n"
        + _wrap_user_data("memory", _render_memory(entries, today))
    )
    layers: dict[str, list] = {}
    for e in entries:
        layers.setdefault("core" if e.context == _CORE_CONTEXT else e.context, []).append(e)
    case = s.Case(
        id="t", kind="memory_review", title="t", stress="t",
        memory_layers={k: _render_entries_for_prompt(v, today) for k, v in layers.items()},
    )
    built = s.build_case(None, case, s.load_suite())
    assert built.messages[0]["content"] == expected
    assert "[EXPIRED]" in expected and "LAYER core:" in expected
    assert built.system == ["<PROMPT memory_review>"]
    assert built.max_tokens == _MAX_TOKENS


def test_playback_blocks_follow_production_order(fake_prompts) -> None:
    from app.services import coach_playback

    suite = s.load_suite()
    first = s.build_case(None, suite.case("playback-opening-framing"), suite)
    assert first.system[0] == "<PROMPT coach_system>"
    assert first.system[2] == "<PROMPT coach_playback_addendum>"
    # English, no notes on a first turn: only the marker reminder follows.
    assert first.system[3:] == [STAGE_REMINDER]

    shown = s.build_case(None, suite.case("playback-after-shown"), suite)
    assert shown.system[3].startswith("NOTE: the directions you reflected back have been shown")
    assert "- Payment routing specialist at a larger fintech" in shown.system[3]

    hint_case = suite.case("playback-depth-hint")
    hint = s.build_case(None, hint_case, suite)
    assert hint.system[3].startswith("NOTE: the directions could not yet be formed.")
    assert hint_case.depth_hint in hint.system[3]

    last = suite.case("playback-thin-not-ready").model_copy(update={"turns_left": 0})
    assert s.playback_notes(last) == [coach_playback.turns_left_note(0, False)]

    assert "coach_playback_addendum" in s.kinds_exercised(suite.case("playback-ready-rich"))
    assert "coach_playback_addendum" not in s.kinds_exercised(suite.case("coach-opening"))
    plain = s.build_case(None, suite.case("coach-opening"), suite)
    assert "<PROMPT coach_playback_addendum>" not in plain.system


def test_playback_outside_the_coach_context_is_rejected(monkeypatch) -> None:
    s.load_suite.cache_clear()
    real = s._read_yaml

    def broken(name):
        data = real(name)
        if name == "cases.yaml":
            bad = {**next(c for c in data if c["id"] == "coach-opening")}
            data = [*data, {**bad, "id": "t", "context": "promotion", "playback": True}]
        return data

    monkeypatch.setattr(s, "_read_yaml", broken)
    try:
        with pytest.raises(s.SuiteError, match="playback applies to coach_system"):
            s.load_suite()
    finally:
        s.load_suite.cache_clear()


def test_summary_cases_end_with_the_summary_mode_note(fake_prompts) -> None:
    from app.agents.coach import SYNTHESIS_MODE_NOTE

    suite = s.load_suite()
    for case in suite.cases:
        built = s.build_case(None, case, suite)
        if case.kind in s.SYNTHESIS_CONTEXT:
            assert built.system[-1] == SYNTHESIS_MODE_NOTE, case.id
        elif case.kind == "coach_system":
            assert SYNTHESIS_MODE_NOTE not in built.system, case.id


def test_offer_cases_render_production_offer_sections(fake_prompts) -> None:
    suite = s.load_suite()
    two = suite.case("synthesis-offer-two-offers")
    built = s.build_case(None, two, suite)
    strategy = next(b for b in built.system if "## Positioning" in b)
    # Same function as agents._strategy_context, after Positioning.
    assert strategy.endswith(s.render_offers(two.id, two.offers))
    assert "## Current job offers (decision context)" in strategy
    assert f"job_id: {s.offer_job_id(two.id, 1)}" in strategy
    assert "comp range: 98000–98000 EUR" in strategy
    assert s.offer_job_id(two.id, 1) == s.offer_job_id(two.id, 1)

    one = suite.case("synthesis-negotiation-script-sections")
    strategy = next(b for b in s.build_case(None, one, suite).system if "## Positioning" in b)
    assert "## Offer on the table (negotiation anchor)" in strategy
    assert "## Current job offers" not in strategy

    plain = s.build_case(None, suite.case("coach-opening"), suite)
    assert not any("## Offer" in b or "## Current job offers" in b for b in plain.system)


def test_offers_outside_coach_cases_are_rejected(monkeypatch) -> None:
    s.load_suite.cache_clear()
    real = s._read_yaml

    def broken(name):
        data = real(name)
        if name == "cases.yaml":
            bad = {**next(c for c in data if c["kind"] == "tailoring")}
            data = [*data, {**bad, "id": "t", "offers": [{"title": "PM", "company": "X"}]}]
        return data

    monkeypatch.setattr(s, "_read_yaml", broken)
    try:
        with pytest.raises(s.SuiteError, match="offers apply to coach"):
            s.load_suite()
    finally:
        s.load_suite.cache_clear()
