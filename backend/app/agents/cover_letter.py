from typing import Any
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

# Output ceiling for the cover letter. Raised 4000 -> 8000 (2026-08-21).
#
# Why: measured against 90 days of production `llm_usage`, cover_letter
# peaked at 3540 output tokens against the 4000 ceiling — 11% headroom, the
# tightest margin of any agent not deliberately capped low. Mean was 2361.
#
# The sample is 6 calls across 3 invite-gated users, so 3540 is a weak
# estimate of the real tail and the true p95 is very likely above it. That
# argues for raising now rather than waiting for a truncation report: the
# guard below turns a cut-off letter into a 502 the user must retry, and
# before the guard existed the partial letter was persisted to
# `jobs.cover_letter_md` and rendered straight to DOCX.
#
# A cap is not an allocation — billing follows tokens actually generated —
# so the cost of headroom is latency, not spend (same reasoning as
# assessor.py's 8k -> 16k raise).
#
# The latency trade is real but not measured. `interview` sits at a
# similar 5104/6000 and was deliberately lowered 10k -> 6k on 2026-05-17 to
# stop 504s behind the NAS nginx `proxy_read_timeout`. That reverse proxy is
# gone (Render fronts the API now) so the precedent does not transfer
# directly, but POST /jobs/{id}/cover-letter is still synchronous. If 504s
# appear on this route, this constant is the first thing to look at.
_MAX_TOKENS = 8000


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
    strategy = _strategy_context(db, account_id, include_mood=False)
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
    meta: dict[str, Any] = {}
    md = call(
        "cover_letter", db, account_id,
        system_blocks=system,
        user_text=user,
        max_tokens=_MAX_TOKENS,
        prompt_kind="cover_letter",
        effort_override=effort_override,
        meta=meta,
    )
    if meta.get("stop_reason") == "max_tokens":
        # Prose truncation is silent. The JSON agents (linkedin, normalizer,
        # cv_splitter, the enrich extractors) get this check for free — a
        # response cut off mid-object fails `_extract_json` outright. A cover
        # letter cut off mid-paragraph is still a valid string, so it flows
        # through to the DOCX renderer and out to an employer with the closing
        # missing. Same rationale as cv_composer: fail loud rather than return
        # a document that looks fine until you reach the end.
        raise LLMError(
            "cover_letter output truncated at max_tokens — refusing to "
            "return a partial letter"
        )
    return md
