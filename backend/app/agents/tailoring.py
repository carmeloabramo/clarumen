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
from app.models.account import Account
from app.models.strategy import MasterCV
from app.services.cv_header import apply_profile_header


def tailor_cv(
    db: Session,
    account_id: UUID,
    job_text: str,
    variant: str,
    target_language: str | None = None,
) -> str:
    prompt = get_prompt(db, "tailoring")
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
    # Tailored CVs follow the user's chosen cv_language by default. The API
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
    md = call(
        "tailoring", db, account_id,
        system_blocks=system,
        user_text=user,
        max_tokens=6000,
        prompt_kind="tailoring",
    )
    # Authoritative contact header from the structured profile — supersedes
    # whatever the baseline CV / imported document carried.
    return apply_profile_header(md, db.get(Account, account_id))


# Operational directive layered on top of the canonical `tailoring` prompt
# when the user asks to condense an already-tailored CV that rendered to
# more than 2 pages. Keeps the tailoring prompt as the single source of the
# CV rules; this only switches the model into "compress this existing draft"
# mode and re-states the no-employment-gap guardrail explicitly.
_CONDENSE_DIRECTIVE = (
    "# Condense pass\n"
    "The baseline below is a CV you previously tailored. It renders to {pages} "
    "pages and MUST fit within 2 pages. Compress the existing draft — do not "
    "re-tailor from scratch.\n"
    "- Never delete a role. Every position keeps its title, company, and dates. "
    "Creating an employment gap is not allowed.\n"
    "- Cut length by trimming bullets on the LEAST job-relevant roles first, "
    "then folding the oldest / least-relevant roles into a single "
    "'Earlier Experience' section (title, company, dates only — no bullets). "
    "Similar roles may be grouped under one heading.\n"
    "- Keep the most job-relevant roles in full detail. Cut projects, "
    "certifications, and filler — not roles.\n"
    "- Write in the same language as the baseline CV.\n"
    "- Output the full condensed CV in the normal markdown contract "
    "(first character '#', no preface, no code fence)."
)


def condense_cv(
    db: Session,
    account_id: UUID,
    job_text: str,
    current_md: str,
    current_pages: int,
    target_language: str | None = None,
) -> str:
    """Compress an already-tailored CV down to ≤2 pages without dropping any
    role (no employment gaps). Reuses the canonical `tailoring` prompt plus a
    condense directive; the baseline is the current tailored markdown, not the
    master CV, so the model edits down rather than starting over."""
    prompt = get_prompt(db, "tailoring")
    strategy = _strategy_context(db, account_id)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": _CONDENSE_DIRECTIVE.format(pages=current_pages)},
    ]
    # Same authoritative language gate tailor_cv uses — the soft "same language
    # as the baseline" line in _CONDENSE_DIRECTIVE is not enough on its own; a
    # non-English account would otherwise risk a condense pass that reverts to
    # English. Default resolves to the account cv_language, matching tailor_cv.
    lang = target_language or _account_cv_language(db, account_id)
    directive = _language_directive(lang)
    if directive:
        system.append({"type": "text", "text": directive})
    cv_block = _wrap_user_data("current_tailored_cv", current_md)
    jd_block = _wrap_pasted("job_ad", job_text)
    user = (
        f"# Current tailored CV (renders to {current_pages} pages — too long)\n\n"
        f"{cv_block}\n\n# Job ad\n\n{jd_block}"
    )
    md = call(
        "tailoring", db, account_id,
        system_blocks=system,
        user_text=user,
        max_tokens=6000,
        prompt_kind="tailoring",
    )
    return apply_profile_header(md, db.get(Account, account_id))
