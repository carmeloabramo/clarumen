"""The eval prompt resolver reads migration literals the way Python does.

Regression for the regex scanner it replaced: on 0173 (topic_classifier,
single-quoted `_NEW_CONTENT`) it returned the 17-char `"[...truncated...]"`
literal found inside the body, so the topic evals tested nothing. The
end-to-end check against a migrated database lives in
tests/integration/test_eval_prompt_bodies_pg.py.
"""
from __future__ import annotations

import pytest

from tests.evals.prompt_bodies import PromptBodyError, latest_db_body, module_constants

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
