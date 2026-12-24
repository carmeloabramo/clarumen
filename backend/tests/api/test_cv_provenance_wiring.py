"""AST wiring guards for claim provenance (plan Step 3, migration 0202).

- the endpoint exists, calls the verifier, stores `cv_provenance`, and tracks
  AFTER commit;
- the tailor and condense endpoints are UNTOUCHED — the verifier is a second
  pass, never a change to the generating call (grep-the-source guard in the
  style of test_tailoring_verified_length.py);
- the verifier routes through `call()` with the new kind (no fifth bypass);
- `JobDetailOut` exposes `cv_provenance` + `cv_provenance_stale`;
- no migration >= 0201 sets `_KIND` to an existing prompt kind (the owner's
  no-prompt-edit rule, made mechanical).
"""

from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_JOBS_SRC = (_BACKEND / "app" / "api" / "jobs.py").read_text(encoding="utf-8")
_JOBS_TREE = ast.parse(_JOBS_SRC)
_AGENT_SRC = (_BACKEND / "app" / "agents" / "cv_provenance.py").read_text(encoding="utf-8")
_AGENT_TREE = ast.parse(_AGENT_SRC)


def _fn(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _cls(tree: ast.Module, name: str) -> ast.ClassDef:
    return next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == name)


def _calls_in_order(fn: ast.AST) -> list[str]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            name = (
                f.id if isinstance(f, ast.Name)
                else (f.attr if isinstance(f, ast.Attribute) else None)
            )
            if name:
                found.append((node.lineno, name))
    return [n for _, n in sorted(found)]


def test_endpoint_runs_the_verifier_stores_and_tracks_after_commit() -> None:
    fn = _fn(_JOBS_TREE, "check_provenance")
    calls = _calls_in_order(fn)
    assert "check_cv_provenance" in calls
    assert "commit" in calls and "track" in calls
    assert calls.index("commit") < calls.index("track")
    src = ast.unparse(fn)
    assert "j.cv_provenance = " in src
    assert "status_code=409" in src, "no tailored CV → 409"


def test_tailor_and_condense_do_not_call_the_verifier() -> None:
    """Tailoring latency must not move: the frontend fires the check after
    the tailor/condense response returns."""
    for name in ("tailor", "condense_tailored_cv"):
        assert "check_cv_provenance" not in _calls_in_order(_fn(_JOBS_TREE, name)), name


def test_tailor_body_and_agent_untouched() -> None:
    body = ast.unparse(_cls(_JOBS_TREE, "TailorBody"))
    assert "provenance" not in body.lower()
    tailoring_src = (_BACKEND / "app" / "agents" / "tailoring.py").read_text(encoding="utf-8")
    assert "provenance" not in tailoring_src.lower(), "the generating agent must stay untouched"


def test_verifier_routes_through_call_with_the_new_kind() -> None:
    fn = _fn(_AGENT_TREE, "check_cv_provenance")
    # `call_json` is `call()` plus parsing and one retry (agents/__init__.py).
    assert {"call", "call_json"} & set(_calls_in_order(fn))
    assert 'PROMPT_KIND = "cv_provenance"' in _AGENT_SRC
    assert "anthropic" not in _AGENT_SRC.lower(), "no fifth call() bypass"


def test_job_detail_exposes_provenance_and_staleness() -> None:
    cls = _cls(_JOBS_TREE, "JobDetailOut")
    src = ast.unparse(cls)
    assert "cv_provenance" in src and "cv_provenance_stale" in src


#: Edits to an existing prompt kind that the owner approved one by one. The
#: rule below was written for the compounding-loop work and is kept as a
#: standing guard: a prompt edit after 0200 must be listed here, with who
#: approved it and why, or the suite fails. Do not add an entry to make a
#: test pass — add it because the owner said yes to that specific change.
_SIGNED_OFF_PROMPT_EDITS: set[tuple[str, str]] = {
    # coach_system v14 (2026-11-14): four splices so the base prompt knows
    # about the human-coach actions block added in 0205. Proposed by the
    # prompt-engineer review of coach features B3; the owner chose "allow
    # this one edit" when asked about this guard directly.
    ("0206_coach_system_v14_human_coach_actions.py", "coach_system"),
    # topic_classifier v6 (2026-12-05): Phase 1 PR 4 of the Dec 2026 prompt
    # fix plan (HR/legal and career translation on-topic, app_help reason,
    # multilingual injection). The owner chose "Allow this edit" when asked
    # about this guard directly for this migration.
    ("0213_topic_classifier_v6_app_help.py", "topic_classifier"),
    # safety_distress v5 (2026-12-05): Phase 1 PR 5 of the Dec 2026 prompt
    # fix plan (explicit self-harm wording as hyperbole >= medium, IT/ES/FR
    # exemplars). The owner chose "Allow this edit" when asked about this
    # guard directly for this migration.
    ("0214_safety_distress_v5_explicit_hyperbole.py", "safety_distress"),
    # Five import-extractor prompts (2026-12-05): Phase 1 PR 7 of the Dec 2026
    # prompt fix plan (DATA HANDLING clause for the pasted-content envelope;
    # role_summary_restructurer also drops its 3-bullet floor). The owner
    # chose "Allow these five edits" when asked about this guard directly.
    ("0215_enrich_clean_v4_data_handling.py", "enrich_clean"),
    ("0216_career_base_extract_v5_data_handling.py", "career_base_extract"),
    ("0217_achievements_extract_v2_data_handling.py", "achievements_extract"),
    ("0218_linkedin_extract_v2_data_handling.py", "linkedin_extract"),
    ("0219_role_summary_restructurer_v4_no_floor.py", "role_summary_restructurer"),
    # career_base_extract v6 (2026-12-05): null start_date for undated roles,
    # paired with 0220 (owner decision 5). The owner chose "Allow this edit"
    # when asked about this guard directly for this migration.
    ("0221_career_base_extract_v6_undated_roles.py", "career_base_extract"),
    # achievements_extract v3 (2026-12-05): returns {"achievements": [...]}
    # instead of a bare array so it can share call_json (Phase 1 PR 8). The
    # owner chose "Allow this edit" when asked about this guard directly.
    ("0222_achievements_extract_v3_object.py", "achievements_extract"),
    # coach_memory_compact retired (2026-12-05): unread since 0193; the owner
    # asked for its removal and chose "Allow this edit" when asked about this
    # guard directly for this migration.
    ("0223_prompt_cleanup_version_cap.py", "coach_memory_compact"),
    # coach_memory_compact_ops v2 (2026-12-05): P0 fix 2 of the Dec 2026
    # memory review (DATES section, optional valid_until). The owner chose
    # "Allow this edit" when asked about this guard directly for this migration.
    ("0225_coach_memory_dates.py", "coach_memory_compact_ops"),
    # assessment v5 (2026-12-05): tier B for 2+ soft gaps, no inferred work
    # authorisation, IT/ES/FR hidden signals (Phase 2 PR 9). The owner chose
    # "Allow this edit" when asked about this guard directly for this migration.
    ("0230_assessment_v5_tiers_auth_signals.py", "assessment"),
    # interview prompts (2026-12-05, Phase 2 PR 13): "[your part?]" for
    # we-only sources, questions in the job ad's language, feedback language.
    # The owner chose "Allow these edits" when asked about this guard directly
    # for these three migrations.
    ("0231_interview_prep_v4_we_only_sources.py", "interview_prep"),
    ("0232_interview_mock_questions_v2_ad_language.py", "interview_mock_questions"),
    ("0233_interview_mock_feedback_v2_language_we_only.py", "interview_mock_feedback"),
    # normalize_ad v6 (2026-12-05, Phase 2 PR 10): monthly/net pay null, European
    # numbers, multilingual remote phrases. The owner chose "Allow this edit"
    # when asked about this guard directly for this migration.
    ("0234_normalize_ad_v6_eu_pay_remote.py", "normalize_ad"),
    # CV family (2026-12-05, Phase 2 PR 11): tailoring v19, cv_composer v11
    # (+ Sonnet pin), cv_splitter v4. The owner chose "Allow these edits" when
    # asked about this guard directly for these three migrations.
    ("0235_tailoring_v19_contradictions.py", "tailoring"),
    ("0236_cv_composer_v11_style_only_sonnet.py", "cv_composer"),
    ("0237_cv_splitter_v4_translated_headings.py", "cv_splitter"),
    # Letters, LinkedIn, career brief (2026-12-05, Phase 2 PR 12): cover_letter
    # v5, linkedin v6, career_brief_compose v5. The owner chose "Allow these
    # edits" when asked about this guard directly for these three migrations.
    ("0238_cover_letter_v5_company_facts_languages.py", "cover_letter"),
    ("0239_linkedin_v6_looking_for_toggle.py", "linkedin"),
    ("0240_career_brief_v5_privacy_voice_headings.py", "career_brief_compose"),
    # Coach turn prompts (2026-12-05, Phase 2 PR 14): seven coach prompts. The
    # owner chose "Allow these edits" when asked about this guard directly for
    # these seven migrations.
    ("0241_coach_system_v15_no_dev_notes.py", "coach_system"),
    ("0242_coach_career_base_v5_no_number_pressure.py", "coach_career_base_addendum"),
    ("0243_coach_offer_decision_v5_neither_deadlines.py", "coach_offer_decision_addendum"),
    ("0244_coach_role_fit_v2_corrections.py", "coach_role_fit_addendum"),
    ("0245_coach_promotion_v5_dedupe.py", "coach_promotion_addendum"),
    ("0246_coach_negotiation_v2_current_data_country_norms.py", "coach_negotiation_addendum"),
    ("0247_coach_extractor_v4_language_echo.py", "coach_extractor"),
    # Coach summary prompts (2026-12-05, Phase 2 PR 15): five synthesis prompts.
    # The owner chose "Allow these edits" when asked about this guard directly
    # for these five migrations.
    ("0248_coach_synthesis_v6_quotes_chat_signal.py", "coach_synthesis"),
    ("0249_coach_offer_synthesis_v4_null_lean.py", "coach_offer_decision_synthesis"),
    ("0250_coach_promotion_synthesis_v3_quotes.py", "coach_promotion_synthesis"),
    ("0251_coach_negotiation_synthesis_v2_quotes.py", "coach_negotiation_synthesis"),
    ("0252_coach_role_fit_synthesis_v2_quotes.py", "coach_role_fit_synthesis"),
    # Coach summary CV handoff (2026-12-05, Phase 2 PR 15b): coach_synthesis
    # v7 drops cv_md. The owner chose "Allow this edit" when asked about this
    # guard directly for this migration.
    ("0253_coach_synthesis_v7_no_cv.py", "coach_synthesis"),
    # 0254-0268: developer-note cleanup (Phase 3 PR 16); owner signed off 2026-12-05.
    ("0254_career_brief_compose_no_dev_notes.py", "career_brief_compose"),
    ("0255_coach_career_base_addendum_no_dev_notes.py", "coach_career_base_addendum"),
    ("0256_coach_extractor_no_dev_notes.py", "coach_extractor"),
    ("0257_coach_offer_decision_addendum_no_dev_notes.py", "coach_offer_decision_addendum"),
    ("0258_coach_offer_decision_synthesis_no_dev_notes.py", "coach_offer_decision_synthesis"),
    ("0259_coach_promotion_addendum_no_dev_notes.py", "coach_promotion_addendum"),
    ("0260_coach_promotion_synthesis_no_dev_notes.py", "coach_promotion_synthesis"),
    ("0261_coach_role_fit_addendum_no_dev_notes.py", "coach_role_fit_addendum"),
    ("0262_coach_synthesis_no_dev_notes.py", "coach_synthesis"),
    ("0263_cv_composer_no_dev_notes.py", "cv_composer"),
    ("0264_enrich_clean_no_dev_notes.py", "enrich_clean"),
    ("0265_intent_classifier_no_dev_notes.py", "intent_classifier"),
    ("0266_linkedin_no_dev_notes.py", "linkedin"),
    ("0267_role_summary_restructurer_no_dev_notes.py", "role_summary_restructurer"),
    ("0268_topic_classifier_no_dev_notes.py", "topic_classifier"),
    # Fit report voice (2026-12-07): assessment v6 writes to the person ("you").
    # The owner asked for this edit directly ("do the fit report v6").
    ("0274_assessment_v6_second_person.py", "assessment"),
    # Same voice fix for six more user-read prompts (2026-12-07). The owner
    # asked for these edits directly ("fix the other six prompts").
    ("0275_interview_prep_second_person.py", "interview_prep"),
    ("0276_coach_synthesis_second_person.py", "coach_synthesis"),
    ("0277_coach_role_fit_synthesis_second_person.py", "coach_role_fit_synthesis"),
    ("0278_coach_offer_decision_synthesis_second_person.py", "coach_offer_decision_synthesis"),
    ("0279_coach_promotion_synthesis_second_person.py", "coach_promotion_synthesis"),
    ("0280_coach_negotiation_synthesis_second_person.py", "coach_negotiation_synthesis"),
    # Topic classifier v7 (2026-12-07): four real career messages refused as
    # off-topic. The owner approved the fix after reviewing the refusals
    # ("yes" to the v7 prompt, eval cases and display fix).
    ("0285_topic_classifier_v7_continuations_app_career.py", "topic_classifier"),
    # coach_extractor v5 (2026-12-11): MCP coach parity, five new proposal
    # types (job, outcome, credential, outside test result, note). The owner
    # chose "Approve" on the sign-off card for this migration's prompt.
    ("0294_coach_extractor_v5_capture.py", "coach_extractor"),
    # safety_distress v6 (2026-12-24): fear of a wrong career choice is normal
    # career talk. The owner approved the rule and its examples; merge waits on
    # the live-model eval result file.
    ("0299_safety_distress_v6_career_fear.py", "safety_distress"),
    # coach_career_base_addendum v7 (2026-12-24): start with what happened when
    # the person has no number in mind. The owner chose "Approve this wording"
    # on the sign-off card for this migration's prompt.
    ("0300_coach_career_base_no_number_in_mind.py", "coach_career_base_addendum"),
}


def _module_kind_constants(source: str) -> list[str]:
    kinds = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if not (isinstance(value, ast.Constant) and isinstance(value.value, str)):
            continue
        kinds += [value.value for t in targets if isinstance(t, ast.Name) and "KIND" in t.id]
    return kinds


def test_no_migration_after_0200_edits_an_existing_prompt_kind() -> None:
    """Owner's rule (2026-09-06): no existing agent prompt is edited during
    the compounding-loop work. Mechanical form: any migration numbered >
    0200 that declares `_KIND` (the audit-migration convention) must name
    a kind no earlier migration seeded.

    Reads every module-level string constant whose name contains `KIND`
    (`_KIND`, `_KIND_NEW`, `_RETIRED_KIND`, ...) with `ast`, so quote style
    and naming cannot slip an edit past it. A double-quote-only regex did
    until 2026-12-09, and ten pre-0200 migrations use single quotes."""
    versions = _BACKEND / "alembic" / "versions"
    earlier_kinds: set[str] = set()
    later: list[tuple[str, str]] = []
    for path in sorted(versions.glob("0*.py")):
        num = int(path.name[:4])
        for kind in _module_kind_constants(path.read_text(encoding="utf-8")):
            if num <= 200:
                earlier_kinds.add(kind)
            else:
                later.append((path.name, kind))
    for name, kind in later:
        if (name, kind) in _SIGNED_OFF_PROMPT_EDITS:
            continue
        assert kind not in earlier_kinds, f"{name} edits existing prompt kind {kind!r}"
