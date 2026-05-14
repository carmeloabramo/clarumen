from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_interface_language,
    _extract_json,
    _language_directive,
    _strategy_context,
    call,
    get_prompt,
)

_THINKING_BUDGET = 12_000


def assess_job(
    db: Session,
    profile_id: UUID,
    job_text: str,
    account_id: UUID | None = None,
) -> dict:
    prompt = get_prompt(db, "assessment")
    strategy = _strategy_context(db, profile_id)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(_account_interface_language(db, profile_id, account_id=account_id))
    if directive:
        system.append({"type": "text", "text": directive})
    out = call(
        "assessor", db, profile_id,
        system_blocks=system,
        user_text=f"# Job ad\n\n{job_text}",
        max_tokens=8000,
        thinking_budget=_THINKING_BUDGET,
    )
    try:
        return _extract_json(out)
    except LLMError:
        out2 = call(
            "assessor", db, profile_id,
            system_blocks=system,
            user_text=f"# Job ad\n\n{job_text}\n\nReturn ONLY a single valid JSON object matching the schema. No prose.",
            max_tokens=8000,
            thinking_budget=_THINKING_BUDGET,
        )
        return _extract_json(out2)
