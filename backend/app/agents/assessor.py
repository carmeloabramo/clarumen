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

# Output ceiling for the assessment JSON. Raised 8k → 16k (2026-08-20).
#
# Why: truncation here is total loss, not degradation. The assessor returns
# a single JSON object, so a response cut off mid-string fails `_extract_json`
# entirely and costs a full retry (~2 min, ~12c) rather than yielding partial
# output. Production data: 16 of 146 calls (11%) hit the old 8k cap, 6 of 21
# in August alone, with mean output climbing 4.3k (May) → 6.6k (Aug). A cap
# is not an allocation — billing follows tokens actually generated — so a
# generous ceiling is strictly cheaper than one that forces retries.
#
# The two reasons migration 0058 lowered this to 8k are both obsolete:
#   1. "synchronous-endpoint latency risk behind the reverse proxy" —
#      assess_job is now reached only via services/assessment_runner.py from
#      the background worker; api/jobs.py merely enqueues. No HTTP request is
#      held open, so request-timeout pressure no longer applies.
#   2. "paired with 0058 dropping thinking_effort medium → low" — migration
#      0059 already reverted that to 'medium', so the pairing no longer holds.
_MAX_TOKENS = 16000


# Fields the assessment copies from the candidate's documents. They keep the
# source language so the quote still matches the CV it came from.
ASSESSOR_VERBATIM = ["`evidence[].quote` (copied from the candidate's document)"]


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
    directive = _language_directive(
        _account_interface_language(db, account_id), keep_original=ASSESSOR_VERBATIM
    )
    if directive:
        system.append({"type": "text", "text": directive})
    jd_block = _wrap_pasted("job_ad", job_text)
    out = call(
        "assessor", db, account_id,
        system_blocks=system,
        user_text=f"# Job ad\n\n{jd_block}",
        max_tokens=_MAX_TOKENS,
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
            max_tokens=_MAX_TOKENS,
            prompt_kind="assessment",
            effort_override=effort_override,
        )
        return _extract_json(out2)
