from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_cv_language,
    _language_directive,
    _strategy_context,
    call,
    get_prompt,
)
from app.models.strategy import MasterCV

_THINKING_BUDGET = 4_000


def tailor_cv(
    db: Session,
    profile_id: UUID,
    job_text: str,
    variant: str,
    target_language: str | None = None,
    account_id: UUID | None = None,
) -> str:
    prompt = get_prompt(db, "tailoring")
    cv = db.execute(
        select(MasterCV).where(MasterCV.profile_id == profile_id, MasterCV.variant == variant)
    ).scalar_one_or_none()
    if not cv:
        raise LLMError(f"Master CV variant '{variant}' not found")
    strategy = _strategy_context(db, profile_id)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    # Tailored CVs follow the user's chosen cv_language by default. The API
    # endpoint may pass target_language to override per-call (e.g. when the
    # frontend confirmation modal lets the user pick the JD's language for a
    # specific job).
    lang = target_language or _account_cv_language(db, profile_id, account_id=account_id)
    directive = _language_directive(lang)
    if directive:
        system.append({"type": "text", "text": directive})
    user = f"# Selected baseline CV (variant: {variant})\n\n{cv.content_md}\n\n# Job ad\n\n{job_text}"
    return call(
        "tailoring", db, profile_id,
        system_blocks=system,
        user_text=user,
        max_tokens=6000,
        thinking_budget=_THINKING_BUDGET,
    )
