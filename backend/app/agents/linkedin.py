from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import _extract_json, _strategy_context, call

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
- Do NOT emit an Experience section. LinkedIn's Experience renders from the candidate's structured career roles separately."""


def generate_linkedin(db: Session, account_id: UUID) -> dict:
    """Generate structured LinkedIn fields (headline + about + top_skills)
    from the candidate's strategy library. Returns the dict directly so the
    API layer can persist into the LinkedInProfile row without an
    intermediate markdown round-trip."""
    strategy = _strategy_context(db, account_id)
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
