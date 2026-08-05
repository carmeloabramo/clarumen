"""Tests for cv_splitter language selection (cv_language not interface_language).

Regression test for Phase 1.8 prompt-audit fix: cv_splitter must derive
variant language from account.cv_language, not account.interface_language.
Monkeypatch call() and get_prompt() to avoid DB/LLM infrastructure.
"""

from __future__ import annotations

import inspect
from uuid import uuid4

import pytest

from app.agents.cv_splitter import split_cv_into_variants


def test_language_directive_uses_cv_language(monkeypatch: pytest.MonkeyPatch) -> None:
    """split_cv_into_variants must pass a language directive derived from
    cv_language (not interface_language) to the LLM call.

    Scenario: account with interface_language='en' (English UI) and cv_language='it'
    (Italian CV). The output variants must be in Italian, so the system_blocks
    must contain a directive that says "Respond in Italian".
    """
    account_id = uuid4()
    cv_text = "Senior Engineer at ACME Corp, 2015-2020"

    # Track system_blocks passed to call()
    captured_system_blocks: list[list[dict]] = []

    def mock_call(*args, **kwargs):
        if "system_blocks" in kwargs:
            captured_system_blocks.append(kwargs["system_blocks"])
        # Return valid JSON response matching the expected schema
        return '{"variants": [{"title": "Full Role", "content_md": "# Senior Engineer\\n..."}]}'

    def mock_get_prompt(*args, **kwargs):
        return "dummy prompt"

    def mock_account_cv_language(*args, **kwargs):
        return "it"

    monkeypatch.setattr("app.agents.cv_splitter.get_prompt", mock_get_prompt)
    monkeypatch.setattr("app.agents.cv_splitter.call", mock_call)
    monkeypatch.setattr("app.agents.cv_splitter._account_cv_language", mock_account_cv_language)

    # Call the function
    result = split_cv_into_variants(None, account_id, cv_text)

    # Verify system_blocks was captured
    assert len(captured_system_blocks) > 0, "call() was not invoked"
    system_blocks = captured_system_blocks[0]

    # Find a block containing the Italian language directive
    directive_blocks = [
        block for block in system_blocks
        if isinstance(block, dict)
        and "text" in block
        and "Respond in Italian" in block.get("text", "")
    ]
    assert len(directive_blocks) > 0, (
        f"Expected Italian language directive in system_blocks, "
        f"got: {[b.get('text', '')[:100] for b in system_blocks]}"
    )

    # Verify the response was parsed correctly
    assert isinstance(result, list)
    assert len(result) > 0


def test_module_does_not_reference_interface_language() -> None:
    """Regression: cv_splitter module source must not import or reference
    _account_interface_language. This verifies the fix stays applied."""
    import app.agents.cv_splitter

    source = inspect.getsource(app.agents.cv_splitter)
    assert "_account_interface_language" not in source, (
        "Module still references _account_interface_language; "
        "should use _account_cv_language instead"
    )
