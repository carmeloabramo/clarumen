"""Shared agent infrastructure: platform-key LLM calls with per-call usage logging."""

from __future__ import annotations

import json
import logging
import os
import time
import uuid as _uuid_mod
from typing import Any
from uuid import UUID

import httpx
from anthropic import Anthropic, APIConnectionError, RateLimitError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.strategy import (
    AchievementDoc,
    CareerBaseDoc,
    MasterCV,
    PersonalityResult,
    PositioningDoc,
    PromptTemplate,
)

log = logging.getLogger(__name__)

_PROMPT_CACHE: dict[str, tuple[str, float]] = {}
_PROMPT_TTL = 60.0


class LLMError(Exception):
    pass


class BudgetExceeded(LLMError):
    """LLM spend cap reached. Mapped to HTTP 429 by API handlers."""

    def __init__(self, scope: str, message: str):
        super().__init__(message)
        self.scope = scope  # 'profile' | 'global'


def _api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise LLMError("ANTHROPIC_API_KEY not configured")
    return key


def _default_model() -> str:
    return os.environ.get("LLM_MODEL", "claude-opus-4-7")


def get_prompt(db: Session, kind: str) -> str:
    """Load a prompt template from the prompt_templates table with a 60s
    in-process cache. Used by every agent module to fetch its system prompt
    via a DB-editable row (see /admin/prompts). Public despite the bare name
    because it's the canonical cross-module entry point — every agent file
    in app/agents/ depends on it.
    """
    now = time.monotonic()
    hit = _PROMPT_CACHE.get(kind)
    if hit and now - hit[1] < _PROMPT_TTL:
        return hit[0]
    row = db.execute(select(PromptTemplate).where(PromptTemplate.kind == kind)).scalar_one_or_none()
    if not row:
        raise LLMError(f"Prompt template '{kind}' not found")
    _PROMPT_CACHE[kind] = (row.content, now)
    return row.content


_LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "it": "Italian",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "nl": "Dutch",
}


def _resolve_account_id(db: Session, profile_id: UUID, account_id: UUID | None) -> UUID | None:
    """Return the account_id, fetching the Profile only if the caller didn't
    already pass it in. API endpoints typically have ``current_account_id`` in
    scope via the FastAPI dep and should pass it through to skip the lookup.
    """
    if account_id is not None:
        return account_id
    from app.models.profile import Profile

    profile = db.get(Profile, profile_id)
    if not profile or not profile.account_id:
        return None
    return profile.account_id


def _account_interface_language(
    db: Session, profile_id: UUID, account_id: UUID | None = None
) -> str:
    """Look up the interface/coaching language for the account that owns this
    profile. Used by personal-artefact agents (coach, assessor, interview prep,
    CV splitter) to decide which language to respond in.

    Pass ``account_id`` when the caller already has it (e.g. from
    ``current_account_id`` FastAPI dep) to skip the Profile lookup.

    Falls back to ``"en"`` if the profile has no associated account.
    """
    from app.models.account import Account

    aid = _resolve_account_id(db, profile_id, account_id)
    if aid is None:
        return "en"
    account = db.get(Account, aid)
    return account.interface_language if account else "en"


def _account_cv_language(
    db: Session, profile_id: UUID, account_id: UUID | None = None
) -> str:
    """Look up the default CV language for the account that owns this profile.
    Used by job-artefact agents (tailoring, cover_letter) as the default
    ``target_language`` when no per-job override is supplied.

    Pass ``account_id`` when the caller already has it (e.g. from
    ``current_account_id`` FastAPI dep) to skip the Profile lookup.

    Falls back to ``"en"`` (business default) if the profile has no associated
    account.
    """
    from app.models.account import Account

    aid = _resolve_account_id(db, profile_id, account_id)
    if aid is None:
        return "en"
    account = db.get(Account, aid)
    return account.cv_language if account else "en"


def _language_directive(language: str | None) -> str | None:
    """Return a system-block directive instructing the model to respond in the
    given language. Returns ``None`` when the language is unset or ``"en"`` —
    English is the prompt's default voice, so no extra instruction is needed.

    The directive covers both natural-language output (Markdown headings,
    bullets, prose) and the string VALUES inside any structured-output JSON,
    while explicitly preserving JSON keys, enum values, slot identifiers, tier
    letters, and proper nouns. The clauses are written to apply to whichever
    output mode the calling agent uses; the unused clause is harmless noise
    for the model.

    Caller decides where to insert the directive in the ``system_blocks`` list.
    """
    if not language or language == "en":
        return None
    name = _LANGUAGE_NAMES.get(language, language)
    return (
        f"Respond in {name}. All natural-language output — Markdown headings, "
        f"bullets, prose, and the string VALUES inside any JSON object you "
        f"return — must be in {name}. "
        f"Keep JSON keys, enum values, slot identifiers (e.g. 'slot_1', "
        f"'strong', 'blocker', 'apply', 'high'), tier letters (A/B/C), and "
        f"proper nouns (company names, product names, technology names, job "
        f"titles, person names that appear in the source) in their original "
        f"form. The schema stays in English; the user-facing content is in "
        f"{name}."
    )


def _strategy_context(db: Session, profile_id: UUID) -> str:
    career_base = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.profile_id == profile_id)
    ).scalar_one_or_none()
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
    parts.append("## Career Base (full career history)")
    parts.append(
        (career_base.content_md if career_base else "").strip()
        or "(empty — candidate has not filled in their career history yet)"
    )
    parts.append("\n## Master CVs")
    for cv in cvs:
        parts.append(f"\n### Variant: {cv.variant} — {cv.title}\n{cv.content_md or '(empty)'}")
    parts.append("\n## Achievement library")
    parts.append((achievements.content_md if achievements else "").strip() or "(empty)")
    parts.append("\n## Positioning")
    parts.append(positioning.content_md if positioning else "(empty)")
    if personality:
        parts.append("\n## Personality profile")
        parts.append(
            "Reading guide: use these as background, not labels. "
            "High Openness → exploration-friendly framings land better. "
            "High Conscientiousness → structured, step-by-step advice is preferred. "
            "High Extraversion → comfortable with people-facing or public roles. "
            "Top Schwartz values signal what makes work feel meaningful — surface them when weighing trade-offs. "
            "High external WLCS → this person may underweight their own agency; anchor advice to actions they directly control."
        )
        by_kind = {r.test_kind: r.scores for r in personality}
        if "big5" in by_kind:
            s = by_kind["big5"]
            parts.append(
                f"Big Five (OCEAN): Openness {s.get('O', 0):.0f}%, "
                f"Conscientiousness {s.get('C', 0):.0f}%, "
                f"Extraversion {s.get('E', 0):.0f}%, "
                f"Agreeableness {s.get('A', 0):.0f}%, "
                f"Neuroticism {s.get('N', 0):.0f}%"
            )
        if "riasec" in by_kind:
            s = by_kind["riasec"]
            top3 = sorted(s.items(), key=lambda x: x[1], reverse=True)[:3]
            code = "".join(k for k, _ in top3)
            detail = ", ".join(f"{k}: {v:.0f}%" for k, v in top3)
            parts.append(f"Career interests (RIASEC): {code} — {detail}")
        if "schwartz" in by_kind:
            s = by_kind["schwartz"]
            value_names = {
                "ach": "Achievement", "ben": "Benevolence", "con": "Conformity",
                "hed": "Hedonism", "pow": "Power", "sec": "Security",
                "sd": "Self-direction", "sti": "Stimulation", "tra": "Tradition", "uni": "Universalism",
            }
            ranked = sorted(s.items(), key=lambda x: x[1], reverse=True)
            top3 = [(value_names.get(k, k), v) for k, v in ranked[:3]]
            low2 = [(value_names.get(k, k), v) for k, v in ranked[-2:]]
            parts.append(
                "Personal values (Schwartz PVQ-21): "
                f"highest — {', '.join(f'{n} ({v:.0f}%)' for n, v in top3)}; "
                f"lowest — {', '.join(f'{n} ({v:.0f}%)' for n, v in low2)}"
            )
        if "wlcs" in by_kind:
            s = by_kind["wlcs"]
            ext = s.get("external", 50)
            if ext < 33:
                label = "strongly internal"
            elif ext < 50:
                label = "moderately internal"
            elif ext < 67:
                label = "moderately external"
            else:
                label = "strongly external"
            parts.append(f"Work Locus of Control (Spector WLCS): {ext:.0f}/100 — {label}")
    return "\n".join(parts)


def _extract_json(text: str) -> dict:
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


def _record_usage(
    profile_id: UUID,
    agent: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    latency_ms: int,
    ok: bool,
    request_id: str | None = None,
) -> None:
    from app.agents.pricing import cost_cents
    from app.db import SessionLocal
    from app.models.usage import LLMUsage

    session = SessionLocal()
    try:
        session.add(
            LLMUsage(
                profile_id=profile_id,
                agent=agent,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_cents=cost_cents(model, input_tokens, output_tokens),
                latency_ms=latency_ms,
                ok=ok,
                request_id=request_id,
            )
        )
        session.commit()
    except Exception:
        log.warning("Failed to record LLM usage", exc_info=True)
        session.rollback()
    finally:
        session.close()


def call(
    agent_name: str,
    db: Session,
    profile_id: UUID,
    *,
    system_blocks: list[dict[str, Any]],
    user_text: str | None = None,
    messages: list[dict[str, str]] | None = None,
    max_tokens: int = 8000,
    thinking_budget: int | None = None,
) -> str:
    if user_text is None and messages is None:
        raise ValueError("Either user_text or messages must be provided")

    from app.services import budget as _budget
    _budget.check(db, profile_id)

    request_id = str(_uuid_mod.uuid4())[:8]
    model = _default_model()
    client = Anthropic(
        api_key=_api_key(),
        timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=5.0),
    )
    msgs = messages if messages is not None else [{"role": "user", "content": user_text}]
    kwargs: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system_blocks,
        "messages": msgs,
    }
    if thinking_budget:
        kwargs["thinking"] = {"type": "enabled", "budget_tokens": thinking_budget}

    log.info("llm.call agent=%s profile=%s request_id=%s", agent_name, profile_id, request_id)
    t0 = time.monotonic()
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            msg = client.messages.create(**kwargs)
            latency_ms = int((time.monotonic() - t0) * 1000)
            out_parts = [block.text for block in msg.content if getattr(block, "type", None) == "text"]
            if not out_parts:
                raise LLMError("Empty response from model")
            text = "".join(out_parts)
            _record_usage(
                profile_id, agent_name, model,
                msg.usage.input_tokens, msg.usage.output_tokens,
                latency_ms, True, request_id,
            )
            return text
        except (APIConnectionError, RateLimitError) as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(2)
        except LLMError:
            raise

    latency_ms = int((time.monotonic() - t0) * 1000)
    _record_usage(profile_id, agent_name, model, 0, 0, latency_ms, False, request_id)
    raise LLMError(f"LLM unavailable after retry: {last_exc}") from last_exc
