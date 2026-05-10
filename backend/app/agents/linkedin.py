from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import _extract_json, _strategy_context, call

LINKEDIN_SYSTEM = """You are writing LinkedIn profile content for a candidate based on their strategy library.

Generate content for four sections. Return ONLY a JSON object with this exact shape — no prose, no code fences:

{
  "headline": "string — max 220 chars, punchy positioning statement",
  "about": "string — max 2600 chars, first-person narrative bio. Hook in first line. Cover expertise, track record, what drives them, what they are looking for.",
  "experience": [
    {
      "company": "string",
      "title": "string",
      "blurb": "string — 2-4 sentences, narrative style, written for LinkedIn readers not ATS. Focus on scope, impact, and what made this role distinctive."
    }
  ],
  "skills": ["string", ...]
}

Rules:
- Stay truthful — re-emphasise, never invent.
- First-person for About. Third-person-optional for experience blurbs.
- Skills: 10-15 items, ranked by relevance to positioning. Mix hard and soft.
- Headline: lead with value, not job title."""


def generate_linkedin(db: Session, profile_id: UUID) -> str:
    strategy = _strategy_context(db, profile_id)
    system = [
        {"type": "text", "text": LINKEDIN_SYSTEM},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    out = call(
        "linkedin", db, profile_id,
        system_blocks=system,
        user_text="Generate LinkedIn profile content based on the strategy library above.",
        max_tokens=4000,
    )
    data = _extract_json(out)

    lines: list[str] = ["# LinkedIn Profile", ""]
    lines += ["## Headline", "", data.get("headline", ""), ""]
    lines += ["## About", "", data.get("about", ""), ""]
    lines.append("## Experience")
    for exp in data.get("experience", []):
        lines += ["", f"### {exp.get('title', '')} at {exp.get('company', '')}", "", exp.get("blurb", "")]
    skills = data.get("skills", [])
    if skills:
        lines += ["", "## Skills", ""]
        lines += [f"- {s}" for s in skills]
    return "\n".join(lines)
