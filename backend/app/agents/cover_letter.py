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

_THINKING_BUDGET = 2_000


def write_cover_letter(
    db: Session,
    account_id: UUID,
    job_text: str,
    variant: str,
    target_language: str | None = None,
) -> str:
    prompt = get_prompt(db, "cover_letter")
    cv = db.execute(
        select(MasterCV).where(MasterCV.account_id == account_id, MasterCV.variant == variant)
    ).scalar_one_or_none()
    if not cv:
        raise LLMError(f"Master CV variant '{variant}' not found")
    strategy = _strategy_context(db, account_id)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    # Cover letters follow the user's chosen cv_language by default. The API
    # endpoint may pass target_language to override per-call (e.g. when the
    # frontend confirmation modal lets the user pick the JD's language for a
    # specific job).
    lang = target_language or _account_cv_language(db, account_id)
    directive = _language_directive(lang)
    if directive:
        system.append({"type": "text", "text": directive})
    user = f"# Selected baseline CV (variant: {variant})\n\n{cv.content_md}\n\n# Job ad\n\n{job_text}"
    # Anthropic constraint: max_tokens must be strictly greater than
    # thinking_budget. With _THINKING_BUDGET = 2000, max_tokens needs
    # to be above that with headroom for the actual letter.
    return call(
        "cover_letter", db, account_id,
        system_blocks=system,
        user_text=user,
        max_tokens=4000,
        thinking_budget=_THINKING_BUDGET,
    )
