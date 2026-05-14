from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    _account_interface_language,
    _language_directive,
    _strategy_context,
    call,
    get_prompt,
)

_THINKING_BUDGET = 6_000


def interview_prep(
    db: Session,
    profile_id: UUID,
    job_text: str,
    assessment_md: str,
    account_id: UUID | None = None,
) -> str:
    prompt = get_prompt(db, "interview_prep")
    strategy = _strategy_context(db, profile_id)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(_account_interface_language(db, profile_id, account_id=account_id))
    if directive:
        system.append({"type": "text", "text": directive})
    user = f"# Job ad\n\n{job_text}\n\n# Assessment\n\n{assessment_md}"
    return call(
        "interview", db, profile_id,
        system_blocks=system,
        user_text=user,
        max_tokens=4000,
        thinking_budget=_THINKING_BUDGET,
    )
