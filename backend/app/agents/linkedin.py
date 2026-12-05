from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import (
    _account_cv_language,
    _current_role,
    _language_directive,
    _strategy_context,
    call_json,
    get_prompt,
)
from app.models.strategy import MasterCV

# The LinkedIn system prompt now lives in the prompt_templates table
# (kind='linkedin'), seeded by migration 0052_seed_linkedin_prompt and
# editable via /admin/prompts. get_prompt() handles a 60s in-process
# cache and raises LLMError if the row is missing. Matches the pattern
# every other user-facing agent prompt uses (cv_composer, coach_synthesis,
# tailoring, normalizer, assessor, interview, cover_letter).


def looking_for_default(db: Session, account_id: UUID) -> bool:
    """Whether the About should say what the candidate is looking for when the
    user hasn't chosen. Off when a current role is set: the About is public and
    the current employer can read it (owner decision 7, Dec 2026)."""
    return _current_role(db, account_id) is None


def generate_linkedin(
    db: Session, account_id: UUID, *, include_looking_for: bool | None = None
) -> dict:
    """Generate structured LinkedIn fields (headline + about + top_skills)
    from the candidate's strategy library. Returns the dict directly so the
    API layer can persist into the LinkedInProfile row without an
    intermediate markdown round-trip.

    Audit Tier 3 #2: when one master_cvs row has is_linkedin_primary = TRUE,
    that slot's content_md is prepended as a distinguished framing block.
    The all-slots context dump still follows but the prompt instructs the
    model to lean on the primary block. No primary set → behaviour falls
    back to today's all-slots synthesis (no breaking change).

    Single read for both the primary-block and the all-slots dump: the
    master CV rows are pulled here once and passed into _strategy_context
    via the optional ``master_cvs`` kwarg, eliminating the duplicate
    SELECT + read-ordering race that the prior implementation had.
    """
    cvs = (
        db.execute(
            select(MasterCV)
            .where(MasterCV.account_id == account_id)
            .order_by(MasterCV.variant)
        )
        .scalars()
        .all()
    )
    primary = next((cv for cv in cvs if cv.is_linkedin_primary), None)

    strategy = _strategy_context(db, account_id, master_cvs=list(cvs), include_mood=False)
    if primary is not None and (primary.content_md or "").strip():
        # Prepended block — distinguished from the all-slots dump that
        # follows so the model has a clear "lean on this" target.
        primary_block = (
            f"# Primary CV direction (use this framing for headline, about, top skills)\n\n"
            f"Slot: {primary.variant}"
            + (f' — "{primary.title}"' if (primary.title or "").strip() else "")
            + "\n\n"
            f"{primary.content_md.strip()}\n\n"
            f"---\n\n"
        )
        strategy = primary_block + strategy

    looking_for = (
        looking_for_default(db, account_id)
        if include_looking_for is None
        else include_looking_for
    )
    system = [
        {"type": "text", "text": get_prompt(db, "linkedin")},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(_account_cv_language(db, account_id))
    if directive:
        system.append({"type": "text", "text": directive})
    data = call_json(
        "linkedin", db, account_id,
        system_blocks=system,
        user_text=(
            "Generate LinkedIn profile content based on the strategy library above."
            f"\n\nLOOKING FOR: {'on' if looking_for else 'off'}"
        ),
        max_tokens=4000,
        prompt_kind="linkedin",
    )
    return {
        "headline": str(data.get("headline", "") or "")[:220],
        "about": str(data.get("about", "") or "") or None,
        "top_skills": [str(s)[:60] for s in (data.get("top_skills") or []) if str(s).strip()][:20],
    }
