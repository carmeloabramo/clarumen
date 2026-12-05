import json
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_interface_language,
    _language_directive,
    _wrap_pasted,
    call,
    get_prompt,
)

# Every extractor below wraps its input with `_wrap_pasted`, which pairs with
# the DATA HANDLING clause in each prompt (Phase 1 PR 7, 2026-12-05): pasted
# CVs and profiles are the main indirect-injection surface on import.

# The cleaned Career Base is the canonical record every other agent reads, so
# the candidate's own words keep their source language. Only headings the
# model introduces follow the interface language (the enrich_clean prompt
# already says this; the directive used to contradict it).
ENRICH_VERBATIM = [
    "every line of the candidate's own text (role descriptions, bullets, "
    "achievements, summaries) — restructure it, but keep its original language"
]


def clean_career_base(db: Session, account_id: UUID, raw_text: str) -> str:
    system = [{"type": "text", "text": get_prompt(db, "enrich_clean")}]
    directive = _language_directive(
        _account_interface_language(db, account_id), keep_original=ENRICH_VERBATIM
    )
    if directive:
        system.append({"type": "text", "text": directive})
    meta: dict[str, Any] = {}
    cleaned = call(
        "enrich_clean",
        db,
        account_id,
        system_blocks=system,
        user_text=_wrap_pasted("career_history", raw_text),
        max_tokens=6000,
        prompt_kind="enrich_clean",
        meta=meta,
    )
    if meta.get("stop_reason") == "max_tokens":
        # This one returns cleaned prose, not JSON, so the sibling extractors
        # below cannot lend it their parse gate. Its output becomes the
        # Career Base — the document `_strategy_context` feeds to every other
        # agent — so a silent truncation here degrades every downstream call
        # rather than one artefact. Fail loud.
        raise LLMError(
            "enrich_clean output truncated at max_tokens — refusing to "
            "return a partial career base"
        )
    return cleaned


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
        user_text=_wrap_pasted("linkedin_profile", linkedin_md),
        max_tokens=4000,
        prompt_kind="linkedin_extract",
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
        data = json.loads(text, strict=False)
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
        user_text=_wrap_pasted("achievements", achievements_md),
        max_tokens=8000,
        prompt_kind="achievements_extract",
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
        data = json.loads(text, strict=False)
    except json.JSONDecodeError as e:
        raise LLMError(f"Extraction returned non-JSON output: {e}") from e
    if not isinstance(data, list):
        raise LLMError("Extraction did not return a JSON array")
    return data


def extract_career_base_from_md(db: Session, account_id: UUID, career_base_md: str) -> dict:
    """One-time LLM extraction of structured contact, roles, education, and
    credentials from the free-text career_base. Returns
    ``{"contact": {...}, "roles": [...], "education": [...], "credentials": [...]}``
    matching the career_base_extract prompt schema (v4+). Caller validates each
    entry against the relevant Pydantic model before persisting.

    Back-compat: the v2 prompt returned a bare JSON array of roles and v3 omitted
    `contact`; a list response (or a cached object without `contact`) degrades to
    empty contact / roles-only so the shape change never 500s.
    """
    system = [{"type": "text", "text": get_prompt(db, "career_base_extract")}]
    reply = call(
        "career_base_extract",
        db,
        account_id,
        system_blocks=system,
        user_text=_wrap_pasted("career_base", career_base_md),
        max_tokens=8000,
        prompt_kind="career_base_extract",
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
        data = json.loads(text, strict=False)
    except json.JSONDecodeError as e:
        raise LLMError(f"Extraction returned non-JSON output: {e}") from e
    if isinstance(data, list):  # v2 back-compat: bare array of roles
        return {"contact": {}, "roles": data, "education": [], "credentials": []}
    if not isinstance(data, dict):
        raise LLMError("Extraction did not return a JSON object or array")
    contact = data.get("contact")
    return {
        "contact": contact if isinstance(contact, dict) else {},
        "roles": data.get("roles") or [],
        "education": data.get("education") or [],
        "credentials": data.get("credentials") or [],
    }


def extract_roles_from_md(db: Session, account_id: UUID, career_base_md: str) -> list[dict]:
    """Roles-only view of ``extract_career_base_from_md`` — kept for the
    manual-create achievement-mining path (`_extract_achievements_for_role`),
    which only needs the roles' nested achievements."""
    return extract_career_base_from_md(db, account_id, career_base_md)["roles"]
