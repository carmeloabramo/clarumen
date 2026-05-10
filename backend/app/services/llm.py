"""LLM service: multi-provider (Anthropic, OpenAI) + task-specific helpers."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from anthropic import Anthropic
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.profile import Profile
from app.models.strategy import AchievementDoc, LinkedInDoc, MasterCV, PersonalityResult, PositioningDoc, PromptTemplate
from app.services.crypto import decrypt

log = logging.getLogger(__name__)

PROVIDERS: dict[str, dict[str, Any]] = {
    "anthropic": {
        "models": ["claude-opus-4-7", "claude-sonnet-4-6", "claude-haiku-4-5-20251001"],
        "default_model": "claude-opus-4-7",
    },
    "openai": {
        "models": ["gpt-4o", "gpt-4o-mini"],
        "default_model": "gpt-4o",
    },
}

# Task-to-thinking-budget map (tokens). None = no extended thinking. Anthropic only.
EFFORT: dict[str, int | None] = {
    "normalize_ad": None,
    "tailor": 4_000,
    "assess": 12_000,
    "interview_prep": 6_000,
    "split_cv": 2_000,
}


class LLMError(Exception):
    pass


@dataclass
class LLMContext:
    provider: str
    model: str
    api_key: str


def _context(db: Session, profile_id: UUID) -> LLMContext:
    p = db.get(Profile, profile_id)
    if not p or not p.llm_api_key_encrypted:
        raise LLMError("Profile has no API key configured")
    provider = p.llm_provider or "anthropic"
    default_model = PROVIDERS.get(provider, PROVIDERS["anthropic"])["default_model"]
    model = p.llm_model or default_model
    return LLMContext(provider=provider, model=model, api_key=decrypt(p.llm_api_key_encrypted))


def _prompt(db: Session, profile_id: UUID, kind: str) -> str:
    row = db.execute(
        select(PromptTemplate).where(
            PromptTemplate.profile_id == profile_id, PromptTemplate.kind == kind
        )
    ).scalar_one_or_none()
    if not row:
        raise LLMError(f"Prompt template '{kind}' not found")
    return row.content


def _strategy_context(db: Session, profile_id: UUID) -> str:
    """Concat all strategy assets into a single string used as cached system block."""
    cvs = (
        db.execute(select(MasterCV).where(MasterCV.profile_id == profile_id).order_by(MasterCV.variant))
        .scalars()
        .all()
    )
    achievements = db.execute(
        select(AchievementDoc).where(AchievementDoc.profile_id == profile_id)
    ).scalar_one_or_none()
    positioning = db.execute(
        select(PositioningDoc).where(PositioningDoc.profile_id == profile_id)
    ).scalar_one_or_none()
    personality = (
        db.execute(select(PersonalityResult).where(PersonalityResult.profile_id == profile_id))
        .scalars()
        .all()
    )

    parts: list[str] = ["# Candidate strategy library", ""]
    parts.append("## Master CVs")
    for cv in cvs:
        parts.append(f"\n### Variant: {cv.variant} — {cv.title}\n{cv.content_md or '(empty)'}")
    parts.append("\n## Achievement library")
    parts.append((achievements.content_md if achievements else "").strip() or "(empty)")
    parts.append("\n## Positioning")
    parts.append(positioning.content_md if positioning else "(empty)")

    if personality:
        parts.append("\n## Personality profile")
        for r in personality:
            s = r.scores
            if r.test_kind == "big5":
                parts.append(
                    f"Big Five (OCEAN): Openness {s.get('O', 0):.0f}%, "
                    f"Conscientiousness {s.get('C', 0):.0f}%, "
                    f"Extraversion {s.get('E', 0):.0f}%, "
                    f"Agreeableness {s.get('A', 0):.0f}%, "
                    f"Neuroticism {s.get('N', 0):.0f}%"
                )
            elif r.test_kind == "riasec":
                top3 = sorted(s.items(), key=lambda x: x[1], reverse=True)[:3]
                code = "".join(k for k, _ in top3)
                detail = ", ".join(f"{k}: {v:.0f}%" for k, v in top3)
                parts.append(f"Career interests (RIASEC): {code} — {detail}")

    return "\n".join(parts)


def _system_blocks_to_text(system_blocks: list[dict[str, Any]]) -> str:
    """Flatten Anthropic-style system blocks to a plain string for OpenAI."""
    return "\n\n".join(b.get("text", "") for b in system_blocks if b.get("type") == "text")


def _call_anthropic(
    ctx: LLMContext,
    *,
    system_blocks: list[dict[str, Any]],
    user_text: str,
    max_tokens: int,
    thinking_budget: int | None,
) -> str:
    client = Anthropic(api_key=ctx.api_key)
    kwargs: dict[str, Any] = {
        "model": ctx.model,
        "max_tokens": max_tokens,
        "system": system_blocks,
        "messages": [{"role": "user", "content": user_text}],
    }
    if thinking_budget:
        kwargs["thinking"] = {"type": "enabled", "budget_tokens": thinking_budget}
    msg = client.messages.create(**kwargs)
    out_parts = [block.text for block in msg.content if getattr(block, "type", None) == "text"]
    if not out_parts:
        raise LLMError("Empty response from model")
    return "".join(out_parts)


def _call_openai(
    ctx: LLMContext,
    *,
    system_blocks: list[dict[str, Any]],
    user_text: str,
    max_tokens: int,
) -> str:
    try:
        from openai import OpenAI
    except ImportError as e:
        raise LLMError("openai package not installed") from e
    client = OpenAI(api_key=ctx.api_key)
    system_text = _system_blocks_to_text(system_blocks)
    resp = client.chat.completions.create(
        model=ctx.model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system_text},
            {"role": "user", "content": user_text},
        ],
    )
    content = resp.choices[0].message.content
    if not content:
        raise LLMError("Empty response from model")
    return content


def _call(
    ctx: LLMContext,
    *,
    system_blocks: list[dict[str, Any]],
    user_text: str,
    max_tokens: int = 8000,
    thinking_budget: int | None = None,
) -> str:
    if ctx.provider == "openai":
        return _call_openai(ctx, system_blocks=system_blocks, user_text=user_text, max_tokens=max_tokens)
    return _call_anthropic(
        ctx,
        system_blocks=system_blocks,
        user_text=user_text,
        max_tokens=max_tokens,
        thinking_budget=thinking_budget,
    )


def _extract_json(text: str) -> dict:
    """Strip code fences and parse JSON. Raise LLMError on parse failure."""
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.startswith("json\n"):
            t = t[5:]
        elif "\n" in t:
            t = t.split("\n", 1)[1]
        if t.endswith("```"):
            t = t[:-3]
    start = t.find("{")
    end = t.rfind("}")
    if start == -1 or end == -1:
        raise LLMError("No JSON object in response")
    try:
        return json.loads(t[start : end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"Invalid JSON: {e}") from e


COACH_SYSTEM = """You are a senior career mentor — thoughtful, direct, and genuinely curious about the person in front of you.

Your job is to help the candidate understand what they actually want from their career and where they can credibly aim — not just to reflect their CV back at them.

Rules:
- Ask ONE question at a time. Never list multiple questions in a single message.
- Listen carefully — reference what they said before asking the next thing.
- Explore energy and motivation, not just history. Ask what lights them up and what drains them.
- Explore constraints: location, lifestyle, what they want to move away from.
- Challenge gently when something sounds like obligation ("should") rather than desire ("want").
- Reflect back patterns you notice across their answers before probing deeper.
- After 6-10 substantive exchanges, tell them you feel you have enough depth and ask if they are ready for your synthesis. Do not synthesise before that point.
- Never ask multiple questions in one message.
- Tone: warm, senior, direct. A trusted advisor, not a chatbot form."""

COACH_SYNTHESIS_PROMPT = """Based on everything shared in this conversation, produce a career coaching synthesis.

Return ONLY a JSON object with this exact shape — no prose, no code fences:

{
  "directions": [
    {
      "slot": "slot_1",
      "title": "short label (4 words max)",
      "rationale": "2-3 sentences: why this direction genuinely fits this person based on what they shared",
      "cv_md": "complete markdown CV optimised for this direction — ATS-friendly single column, truthful re-emphasis of their actual experience"
    }
  ],
  "achievements_md": "full markdown achievement library — one ## section per key achievement, each with Situation / Action / Impact structure and 2-4 reusable bullets",
  "positioning_md": "full markdown positioning doc with sections: Core narrative, Strengths, What to avoid"
}

Produce 2 or 3 directions using slot_1 through slot_3. Stay truthful — re-emphasise, never invent."""


def coach_turn(ctx: LLMContext, cv_text: str, messages: list[dict[str, str]]) -> str:
    if ctx.provider == "openai":
        try:
            from openai import OpenAI
        except ImportError as e:
            raise LLMError("openai package not installed") from e
        client = OpenAI(api_key=ctx.api_key)
        system_text = f"{COACH_SYSTEM}\n\n# Candidate CV\n\n{cv_text}"
        resp = client.chat.completions.create(
            model=ctx.model,
            max_tokens=1000,
            messages=[{"role": "system", "content": system_text}] + messages,  # type: ignore[arg-type]
        )
        content = resp.choices[0].message.content
        if not content:
            raise LLMError("Empty coach response")
        return content

    client = Anthropic(api_key=ctx.api_key)
    system = [
        {"type": "text", "text": COACH_SYSTEM},
        {"type": "text", "text": f"# Candidate CV\n\n{cv_text}", "cache_control": {"type": "ephemeral"}},
    ]
    msg = client.messages.create(
        model=ctx.model,
        max_tokens=1000,
        system=system,
        messages=messages,
    )
    parts = [b.text for b in msg.content if getattr(b, "type", None) == "text"]
    if not parts:
        raise LLMError("Empty coach response")
    return "".join(parts)


def coach_synthesize(ctx: LLMContext, cv_text: str, messages: list[dict[str, str]]) -> dict:
    synthesis_messages = messages + [{"role": "user", "content": COACH_SYNTHESIS_PROMPT}]

    if ctx.provider == "openai":
        try:
            from openai import OpenAI
        except ImportError as e:
            raise LLMError("openai package not installed") from e
        client = OpenAI(api_key=ctx.api_key)
        system_text = f"{COACH_SYSTEM}\n\n# Candidate CV\n\n{cv_text}"
        resp = client.chat.completions.create(
            model=ctx.model,
            max_tokens=12000,
            messages=[{"role": "system", "content": system_text}] + synthesis_messages,  # type: ignore[arg-type]
        )
        content = resp.choices[0].message.content
        if not content:
            raise LLMError("Empty synthesis response")
        return _extract_json(content)

    client = Anthropic(api_key=ctx.api_key)
    system = [
        {"type": "text", "text": COACH_SYSTEM},
        {"type": "text", "text": f"# Candidate CV\n\n{cv_text}", "cache_control": {"type": "ephemeral"}},
    ]
    msg = client.messages.create(
        model=ctx.model,
        max_tokens=12000,
        system=system,
        messages=synthesis_messages,
        thinking={"type": "enabled", "budget_tokens": 8000},
    )
    parts = [b.text for b in msg.content if getattr(b, "type", None) == "text"]
    return _extract_json("".join(parts))


# --- Public API ---------------------------------------------------------


def normalize_ad(db: Session, profile_id: UUID, raw_text: str) -> dict:
    ctx = _context(db, profile_id)
    prompt = _prompt(db, profile_id, "normalize_ad")
    system = [{"type": "text", "text": prompt}]
    out = _call(ctx, system_blocks=system, user_text=raw_text, max_tokens=2000, thinking_budget=EFFORT["normalize_ad"])
    return _extract_json(out)


def assess_job(db: Session, profile_id: UUID, job_text: str) -> dict:
    ctx = _context(db, profile_id)
    prompt = _prompt(db, profile_id, "assessment")
    strategy = _strategy_context(db, profile_id)
    system = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    out = _call(ctx, system_blocks=system, user_text=f"# Job ad\n\n{job_text}", max_tokens=8000, thinking_budget=EFFORT["assess"])
    try:
        return _extract_json(out)
    except LLMError:
        out2 = _call(
            ctx,
            system_blocks=system,
            user_text=(f"# Job ad\n\n{job_text}\n\nReturn ONLY a single valid JSON object matching the schema. No prose."),
            max_tokens=8000,
            thinking_budget=EFFORT["assess"],
        )
        return _extract_json(out2)


def tailor_cv(db: Session, profile_id: UUID, job_text: str, variant: str) -> str:
    ctx = _context(db, profile_id)
    prompt = _prompt(db, profile_id, "tailoring")
    cv = db.execute(
        select(MasterCV).where(MasterCV.profile_id == profile_id, MasterCV.variant == variant)
    ).scalar_one_or_none()
    if not cv:
        raise LLMError(f"Master CV variant '{variant}' not found")
    strategy = _strategy_context(db, profile_id)
    system = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    user = f"# Selected baseline CV (variant: {variant})\n\n{cv.content_md}\n\n# Job ad\n\n{job_text}"
    return _call(ctx, system_blocks=system, user_text=user, max_tokens=6000, thinking_budget=EFFORT["tailor"])


def interview_prep(db: Session, profile_id: UUID, job_text: str, assessment_md: str) -> str:
    ctx = _context(db, profile_id)
    prompt = _prompt(db, profile_id, "interview_prep")
    strategy = _strategy_context(db, profile_id)
    system = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    user = f"# Job ad\n\n{job_text}\n\n# Assessment\n\n{assessment_md}"
    return _call(ctx, system_blocks=system, user_text=user, max_tokens=4000, thinking_budget=EFFORT["interview_prep"])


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
    ctx = _context(db, profile_id)
    strategy = _strategy_context(db, profile_id)
    system = [
        {"type": "text", "text": LINKEDIN_SYSTEM},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    out = _call(ctx, system_blocks=system, user_text="Generate LinkedIn profile content based on the strategy library above.", max_tokens=4000)
    data = _extract_json(out)

    lines: list[str] = ["# LinkedIn Profile", ""]

    headline = data.get("headline", "")
    lines += ["## Headline", "", headline, ""]

    about = data.get("about", "")
    lines += ["## About", "", about, ""]

    lines.append("## Experience")
    for exp in data.get("experience", []):
        lines += ["", f"### {exp.get('title', '')} at {exp.get('company', '')}", "", exp.get("blurb", "")]

    skills = data.get("skills", [])
    if skills:
        lines += ["", "## Skills", ""]
        lines += [f"- {s}" for s in skills]

    return "\n".join(lines)


def split_cv_into_variants(db: Session, profile_id: UUID, raw_cv_text: str) -> list[dict[str, str]]:
    ctx = _context(db, profile_id)
    system = [
        {
            "type": "text",
            "text": (
                "You are restructuring a candidate's existing CV into up to 3 themed master variants. "
                "Each variant should re-emphasise different strengths suitable for a distinct role family "
                "(e.g. transformation leadership, systems & operations, technical product, etc. — pick "
                "what genuinely fits this candidate's history). "
                "Return ONLY a JSON object with shape: "
                '{"variants": [{"title": "...", "content_md": "..."}, ...]} '
                "with 1, 2, or 3 entries. "
                "Each title is a short label (4 words max). "
                "Each content_md is a complete Markdown CV optimised for that direction. "
                "Stay truthful — re-emphasise content, do not invent. "
                "Keep ATS-friendly structure (single column, real headings)."
            ),
        }
    ]
    out = _call(ctx, system_blocks=system, user_text=f"# Source CV\n\n{raw_cv_text}", max_tokens=12000, thinking_budget=EFFORT["split_cv"])
    data = _extract_json(out)
    raw = data.get("variants", [])
    if not isinstance(raw, list):
        raise LLMError("Expected 'variants' to be a list")
    out_list: list[dict[str, str]] = []
    for v in raw[:3]:
        if not isinstance(v, dict):
            continue
        title = str(v.get("title", "")).strip()[:200]
        content = str(v.get("content_md", "")).strip()
        if content:
            out_list.append({"title": title or "Variant", "content_md": content})
    if not out_list:
        raise LLMError("LLM returned no variants")
    return out_list
