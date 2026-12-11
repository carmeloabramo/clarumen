"""The eval prompt resolver reads migration literals the way Python does.

Regression for the regex scanner it replaced: on 0173 (topic_classifier,
single-quoted `_NEW_CONTENT`) it returned the 17-char `"[...truncated...]"`
literal found inside the body, so the topic evals tested nothing. The
end-to-end check against a migrated database lives in
tests/integration/test_eval_prompt_bodies_pg.py.
"""
from __future__ import annotations

import pytest

from tests.evals.prompt_bodies import (
    PromptBodyError,
    _seed_body,
    body_before,
    latest_db_body,
    module_constants,
)

# Kinds the eval suites load today (conftest autouse fixture + direct imports).
_EVAL_KINDS = {
    "safety_distress": "crisis-detection classifier",
    "topic_classifier": "You classify whether a user message in a CAREER COACHING chat",
    "tailoring": "senior career marketer",
    "cv_composer": "master CV",
    "career_base_extract": "structured data",
}


def test_single_quoted_literal_with_inner_double_quotes() -> None:
    src = "_KIND = 'x'\n_NEW_CONTENT = 'a \"[...truncated...]\" marker'\n"
    assert module_constants(src, ("_NEW_CONTENT",))["_NEW_CONTENT"] == (
        'a "[...truncated...]" marker'
    )


def test_double_quoted_concatenated_and_unicode() -> None:
    src = '_NEW_CONTENT = (\n    "one \\u2014 "\n    "two"\n)\n'
    assert module_constants(src, ("_NEW_CONTENT",))["_NEW_CONTENT"] == "one — two"


def test_docstring_mentions_do_not_count() -> None:
    src = "'''_NEW_CONTENT = \"decoy\"'''\n_NEW_CONTENT = \"real\"\n"
    assert module_constants(src, ("_NEW_CONTENT",))["_NEW_CONTENT"] == "real"


def test_computed_value_is_flagged_not_guessed() -> None:
    src = '_NEW_CONTENT = _PRIOR.replace("a", "b")\n'
    assert module_constants(src, ("_NEW_CONTENT",))["_NEW_CONTENT"] is NotImplemented


@pytest.mark.parametrize("kind", sorted(_EVAL_KINDS))
def test_eval_kinds_resolve_to_full_prompts(kind: str) -> None:
    body = latest_db_body(kind)
    assert len(body) > 1000, f"{kind}: suspiciously short body ({len(body)} chars)"
    assert _EVAL_KINDS[kind] in body


def test_unknown_kind_raises() -> None:
    with pytest.raises(PromptBodyError):
        latest_db_body("no_such_kind")


# Kinds created by a seed migration (`_KIND_NEW` + `_<NAME>_V<n>`) that no
# audit migration has edited yet: their body is the seed's.
_SEED_KINDS = {
    "coach_playback_addendum": ("0273_coach_playback_mode.py", "PLAYBACK MODE"),
    "memory_review": ("0286_memory_review.py", "You review what an AI career coach remembers"),
    "coach_session_wrapup": ("0229_coach_session_wrapup_prompt.py", "You wrap up a career"),
}


@pytest.mark.parametrize("kind", sorted(_SEED_KINDS))
def test_seed_only_kinds_resolve_to_their_seed_body(kind: str) -> None:
    migration, opening = _SEED_KINDS[kind]
    body = latest_db_body(kind)
    assert body.startswith(opening)
    # The eval gate's "before" side of a future edit reads the same body.
    assert body_before(kind, "0287_llm_usage_prompt_version.py") == body
    with pytest.raises(PromptBodyError):
        body_before(kind, migration)


def test_seed_body_needs_exactly_one_versioned_constant() -> None:
    assert _seed_body('_KIND_NEW = "x"\n_X_V1 = "body"\n') == "body"
    assert _seed_body('_KIND_NEW = "x"\n_X_V1 = "a"\n_Y_V2 = "b"\n') is NotImplemented
    assert _seed_body('_KIND_NEW = "x"\n_X_V1 = _BASE + "b"\n') is NotImplemented


def test_bumped_seed_kind_resolves_to_the_bump() -> None:
    # profile_consolidate was seed-only (0228) until 0292 bumped it to v2.
    body = latest_db_body("profile_consolidate")
    assert "`test_result_added`" in body
    before = body_before("profile_consolidate", "0292_profile_consolidate_v2_notes_tests.py")
    assert before.startswith("You maintain the long-term") and "`note_saved`" not in before
