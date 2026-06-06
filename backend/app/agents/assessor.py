from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_interface_language,
    _extract_json,
    _language_directive,
    _strategy_context,
    _wrap_pasted,
    call,
    get_prompt,
)


def assess_job(
    db: Session,
    account_id: UUID,
    job_text: str,
    *,
    effort_override: str | None = None,
) -> dict:
    prompt = get_prompt(db, "assessment")
    strategy = _strategy_context(db, account_id)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(_account_interface_language(db, account_id))
    if directive:
        system.append({"type": "text", "text": directive})
    jd_block = _wrap_pasted("job_ad", job_text)
    out = call(
        "assessor", db, account_id,
        system_blocks=system,
        user_text=f"# Job ad\n\n{jd_block}",
        # 8k matches the retry path's ceiling below and fits a full
        # JSON assessment comfortably. The 16k ceiling was overcautious
        # and contributed to the synchronous-endpoint latency risk
        # behind the reverse proxy (see migration 0058). Paired with
        # migration 0058 dropping thinking_effort 'medium' → 'low'.
        max_tokens=8000,
        prompt_kind="assessment",
        effort_override=effort_override,
    )
    try:
        return _extract_json(out)
    except LLMError:
        out2 = call(
            "assessor", db, account_id,
            system_blocks=system,
            user_text=(
                f"# Job ad\n\n{jd_block}\n\n"
                "Return ONLY a single valid JSON object matching the schema. "
                "First character must be `{`, last character must be `}`. "
                "No code fences. No prose. ASCII straight quotes only. "
                "No trailing commas. No comments."
            ),
            max_tokens=8000,
            prompt_kind="assessment",
            effort_override=effort_override,
        )
        return _extract_json(out2)
