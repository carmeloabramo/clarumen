import json
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import LLMError, call, get_prompt

CAREER_BASE_CLEAN_SYSTEM = """You are restructuring a candidate's career history into a well-organised markdown document.

Rules — CRITICAL:
- Restructure, reformat, and reword for clarity ONLY
- NEVER add facts, metrics, responsibilities, or achievements not present in the source text
- NEVER embellish or inflate any descriptions
- If something is vague or unclear, preserve the vagueness and mark it with [?] so the user can fill it in later
- Do not add a summary, objective, or profile section unless one already exists in the source
- Output format:
  - One ## section per employer (most recent first)
  - ### for role title if multiple roles at the same employer
  - Each role: job title, dates (if available), then bullet points for responsibilities and achievements
- Return ONLY the markdown, no explanations, no code fences"""

ENRICH_SYSTEM = """You are a career historian helping a professional articulate their work experience in rich detail.

You have the candidate's Career Base document in your context. Your job is to identify areas lacking specificity and ask targeted questions one at a time to extract richer, more concrete content. You are NOT providing career advice — you are extracting facts.

Focus on:
- Specific numbers and metrics (team size, budget, revenue impact, system scale, user numbers)
- Business context (why did this project exist? what problem did it solve for the company?)
- Personal vs team contribution (what specifically did YOU do, decide, or own?)
- Before/after comparisons (what measurably changed because of your work?)
- Technical depth (what tools, methods, or approaches did you use and why?)
- Scope and timeline

Rules:
- Ask ONE question at a time
- Reference specific roles, projects, or companies from their Career Base by name
- If they give a vague answer, probe gently for one more specific detail
- After 8-12 substantive exchanges, tell them you have enough and offer to apply the gathered information to their Career Base
- Tone: warm, curious, conversational — like a colleague helping you prep for an interview"""

ENRICH_APPLY_PROMPT = """Based on the enrichment interview above, produce an updated version of the Career Base document.

Rules — CRITICAL:
- Only incorporate facts explicitly stated in the interview conversation
- NEVER invent, embellish, or assume anything not directly said
- Preserve the existing structure exactly — only enrich individual entries with the new detail
- Add specific metrics, context, and detail where the conversation provided them
- Return ONLY the updated Career Base markdown, no explanations or preamble, no code fences"""


def clean_career_base(db: Session, account_id: UUID, raw_text: str) -> str:
    system = [{"type": "text", "text": CAREER_BASE_CLEAN_SYSTEM}]
    return call("enrich_clean", db, account_id, system_blocks=system, user_text=raw_text, max_tokens=6000)


def enrich_turn(db: Session, account_id: UUID, career_base_md: str, messages: list[dict[str, str]]) -> str:
    system = [
        {"type": "text", "text": ENRICH_SYSTEM},
        {"type": "text", "text": f"# Career Base\n\n{career_base_md}", "cache_control": {"type": "ephemeral"}},
    ]
    reply = call("enrich_turn", db, account_id, system_blocks=system, messages=messages, max_tokens=800)
    if not reply:
        raise LLMError("Empty enrich response")
    return reply


def enrich_apply(db: Session, account_id: UUID, career_base_md: str, messages: list[dict[str, str]]) -> str:
    apply_messages = messages + [{"role": "user", "content": ENRICH_APPLY_PROMPT}]
    system = [
        {"type": "text", "text": ENRICH_SYSTEM},
        {"type": "text", "text": f"# Career Base\n\n{career_base_md}", "cache_control": {"type": "ephemeral"}},
    ]
    reply = call(
        "enrich_apply", db, account_id,
        system_blocks=system,
        messages=apply_messages,
        max_tokens=6000,
        thinking_budget=4000,
    )
    if not reply:
        raise LLMError("Empty enrich apply response")
    return reply


def extract_linkedin_from_md(db: Session, account_id: UUID, linkedin_md: str) -> dict:
    """One-time LLM extraction of structured LinkedIn fields from the
    existing free-text linkedin_docs.content_md. Returns a dict matching
    the JSON schema in the linkedin_extract prompt template. Caller is
    responsible for validating against the Pydantic model before persisting.
    """
    system = [{"type": "text", "text": get_prompt(db, "linkedin_extract")}]
    reply = call(
        "linkedin_extract",
        db,
        account_id,
        system_blocks=system,
        user_text=linkedin_md,
        max_tokens=4000,
    )
    if not reply:
        raise LLMError("Empty extraction response")
    text = reply.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.endswith("```"):
            text = text[: text.rfind("```")]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"Extraction returned non-JSON output: {e}") from e
    if not isinstance(data, dict):
        raise LLMError("Extraction did not return a JSON object")
    return data


def extract_achievements_from_md(db: Session, account_id: UUID, achievements_md: str) -> list[dict]:
    """One-time LLM extraction of structured achievements from the existing
    free-text achievement library. Returns a list of dicts matching the
    JSON schema in the achievements_extract prompt template. Caller is
    responsible for validating against the Pydantic model before persisting.
    """
    system = [{"type": "text", "text": get_prompt(db, "achievements_extract")}]
    reply = call(
        "achievements_extract",
        db,
        account_id,
        system_blocks=system,
        user_text=achievements_md,
        max_tokens=8000,
    )
    if not reply:
        raise LLMError("Empty extraction response")
    text = reply.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.endswith("```"):
            text = text[: text.rfind("```")]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"Extraction returned non-JSON output: {e}") from e
    if not isinstance(data, list):
        raise LLMError("Extraction did not return a JSON array")
    return data


def extract_roles_from_md(db: Session, account_id: UUID, career_base_md: str) -> list[dict]:
    """One-time LLM extraction of structured roles from the existing free-text
    career_base. Returns a list of role dicts matching the JSON schema in the
    career_base_extract prompt template. Caller is responsible for validating
    against the Pydantic model before persisting.
    """
    system = [{"type": "text", "text": get_prompt(db, "career_base_extract")}]
    reply = call(
        "career_base_extract",
        db,
        account_id,
        system_blocks=system,
        user_text=career_base_md,
        max_tokens=8000,
    )
    if not reply:
        raise LLMError("Empty extraction response")
    text = reply.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.endswith("```"):
            text = text[: text.rfind("```")]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"Extraction returned non-JSON output: {e}") from e
    if not isinstance(data, list):
        raise LLMError("Extraction did not return a JSON array")
    return data
