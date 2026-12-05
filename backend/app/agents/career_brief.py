"""Career Direction Brief agent — composes a 2-page positioning
artefact from the user's full strategy context + latest coach
synthesis. Audit P1 "one signature artefact" ship.

The brief is a markdown document; the API endpoint renders it to PDF
via the existing `services/pdf.py::render_markdown_pdf` helper. The
prompt seeded by migration 0065 (`career_brief_compose`) drives the
structure + grounding rules.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_cv_language,
    _language_directive,
    _strategy_context,
    call,
    get_prompt,
)


def compose_career_brief(
    db: Session,
    account_id: UUID,
) -> str:
    """Generate the markdown body of the brief. Persistence + PDF
    rendering are the endpoint's responsibility. Sonnet 4.6 by default
    (set on the `career_brief_compose` prompt row when admin pins it).

    Reads `_strategy_context` for the full strategy snapshot — the
    same block every other strategy-touching agent uses, so the
    Anthropic prompt cache stays warm across compose calls within a
    session. Output language follows the account's `cv_language` so
    a user with `cv_language='it'` gets an Italian brief.

    Returns the trimmed markdown body. Raises `LLMError` on empty
    output (matches the cv_composer contract)."""
    strategy = _strategy_context(db, account_id, include_mood=False)
    system: list[dict] = [
        {"type": "text", "text": get_prompt(db, "career_brief_compose")},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(_account_cv_language(db, account_id))
    if directive:
        system.append({"type": "text", "text": directive})

    # The brief is 600-900 words of markdown; 4000 max_tokens is well
    # over the upper bound. No effort_override — the prompt template
    # row decides model + thinking_effort.
    meta: dict[str, Any] = {}
    md = call(
        "career_brief",
        db,
        account_id,
        system_blocks=system,
        user_text="Compose the Career Direction Brief now.",
        max_tokens=4000,
        prompt_kind="career_brief_compose",
        meta=meta,
    )
    if meta.get("stop_reason") == "max_tokens":
        # The empty check below catches a brief that never started; nothing
        # catches one that stopped halfway. The endpoint persists this and
        # renders it to PDF, so a truncated brief becomes a saved artefact
        # missing its final sections. Fail loud (cv_composer contract).
        raise LLMError(
            "career_brief output truncated at max_tokens — refusing to "
            "return a partial brief"
        )
    if not md.strip():
        raise LLMError("career_brief returned empty markdown")
    return md.strip()
