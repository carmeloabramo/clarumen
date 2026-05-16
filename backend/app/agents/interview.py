from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    _account_interface_language,
    _language_directive,
    _strategy_context,
    _wrap_pasted,
    call,
    get_prompt,
)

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
    jd_block = _wrap_pasted("job_ad", job_text)
    assessment_block = _wrap_pasted("assessment_output", assessment_md)
    user = f"# Job ad\n\n{jd_block}\n\n# Assessment\n\n{assessment_block}"
    return call(
        "interview", db, account_id,
        system_blocks=system,
        user_text=user,
        max_tokens=10000,
        prompt_kind="interview_prep",
    )
