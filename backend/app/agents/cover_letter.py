from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_cv_language,
    _language_directive,
    _strategy_context,
    _wrap_pasted,
    _wrap_user_data,
    call,
    get_prompt,
)
from app.models.strategy import MasterCV


def write_cover_letter(
    db: Session,
    account_id: UUID,
    job_text: str,
    variant: str,
    target_language: str | None = None,
    *,
    effort_override: str | None = None,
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
    cv_block = _wrap_user_data(f"master_cv_{variant}", cv.content_md or "")
    jd_block = _wrap_pasted("job_ad", job_text)
    user = (
        f"# Selected baseline CV (variant: {variant})\n\n{cv_block}\n\n"
        f"# Job ad\n\n{jd_block}"
    )
    return call(
        "cover_letter", db, account_id,
        system_blocks=system,
        user_text=user,
        max_tokens=4000,
        prompt_kind="cover_letter",
        effort_override=effort_override,
    )
