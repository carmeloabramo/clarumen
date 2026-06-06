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
    *,
    effort_override: str | None = None,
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
    # `assessment_md` is the assessor agent's own output (post-_extract_json
    # + API formatting), not content the user pasted. Don't wrap it in
    # <pasted_content> — that tag is reserved for user-supplied form input,
    # and mislabelling it here makes the anchor wording wrong. The JD on the
    # other hand IS user-pasted via JobCreate.raw_text → normalize_ad → DB.
    jd_block = _wrap_pasted("job_ad", job_text)
    user = f"# Job ad\n\n{jd_block}\n\n# Assessment\n\n{assessment_md}"
    return call(
        "interview", db, account_id,
        system_blocks=system,
        user_text=user,
        # 6k (down from 10k) keeps p95 under the reverse-proxy
        # proxy_read_timeout window. Interview prep is structured Q&A
        # that comfortably fits in 6k output tokens; the 10k ceiling
        # was overcautious and contributed to the 504s reported on
        # 2026-05-17. Paired with migration 0057 lowering
        # thinking_effort from 'medium' to 'low'.
        max_tokens=6000,
        prompt_kind="interview_prep",
        effort_override=effort_override,
    )
