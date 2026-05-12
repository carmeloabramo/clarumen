from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError, _prompt, _strategy_context, call
from app.models.strategy import MasterCV

_THINKING_BUDGET = 2_000


def write_cover_letter(db: Session, profile_id: UUID, job_text: str, variant: str) -> str:
    prompt = _prompt(db, "cover_letter")
    cv = db.execute(
        select(MasterCV).where(MasterCV.profile_id == profile_id, MasterCV.variant == variant)
    ).scalar_one_or_none()
    if not cv:
        raise LLMError(f"Master CV variant '{variant}' not found")
    strategy = _strategy_context(db, profile_id)
    system = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    user = f"# Selected baseline CV (variant: {variant})\n\n{cv.content_md}\n\n# Job ad\n\n{job_text}"
    return call(
        "cover_letter", db, profile_id,
        system_blocks=system,
        user_text=user,
        max_tokens=2000,
        thinking_budget=_THINKING_BUDGET,
    )
