from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import _extract_json, _strategy_context, call
from app.models.strategy import MasterCV

LINKEDIN_SYSTEM = """You are writing LinkedIn profile content for a candidate based on their strategy library.

Generate content for three sections. Return ONLY a JSON object with this exact shape — no prose, no code fences:

{
  "headline": "string — max 220 chars, punchy positioning statement that goes under the candidate's name on LinkedIn. Lead with value, not job title.",
  "about": "string — max 2600 chars, first-person narrative bio. Hook in first line. Cover expertise, track record, what drives them, what they are looking for.",
  "top_skills": ["string", ...]
}

Rules:
- Stay truthful — re-emphasise, never invent.
- First-person for About.
- top_skills: 10-15 items, ranked by relevance to positioning. Mix hard and soft. LinkedIn surfaces the top 3 prominently.
- Headline: lead with value, not job title.
- Do NOT emit an Experience section. LinkedIn's Experience renders from the candidate's structured career roles separately.

LinkedIn is one consolidated profile, not three variants. When a "Primary CV direction" block is provided at the top of the context, use it as the primary framing for headline, about, and top_skills. Treat the rest of the strategy context (other CV variants, full career history, achievements library) as supporting evidence — never as competing framings. When no Primary CV direction block is present, synthesise across the full strategy library as before."""


def generate_linkedin(db: Session, account_id: UUID) -> dict:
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

    strategy = _strategy_context(db, account_id, master_cvs=list(cvs))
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

    system = [
        {"type": "text", "text": LINKEDIN_SYSTEM},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    out = call(
        "linkedin", db, account_id,
        system_blocks=system,
        user_text="Generate LinkedIn profile content based on the strategy library above.",
        max_tokens=4000,
    )
    data = _extract_json(out)
    return {
        "headline": str(data.get("headline", "") or "")[:220],
        "about": str(data.get("about", "") or "") or None,
        "top_skills": [str(s)[:60] for s in (data.get("top_skills") or []) if str(s).strip()][:20],
    }
