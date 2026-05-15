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
    account_id: UUID,
    job_text: str,
    assessment_md: str,
) -> str:
    prompt = get_prompt(db, "interview_prep")
    strategy = _strategy_context(db, account_id)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(_account_interface_language(db, account_id))
    if directive:
        system.append({"type": "text", "text": directive})
    user = f"# Job ad\n\n{job_text}\n\n# Assessment\n\n{assessment_md}"
    # Anthropic constraint: max_tokens must be strictly greater than
    # thinking_budget (max_tokens covers thinking + visible output). With
    # _THINKING_BUDGET = 6000, max_tokens needs to be above that with
    # headroom for the actual prep markdown.
    return call(
        "interview", db, account_id,
        system_blocks=system,
        user_text=user,
        max_tokens=10000,
        thinking_budget=_THINKING_BUDGET,
    )
