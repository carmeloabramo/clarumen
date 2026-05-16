"""Extract structured proposals from a coach session across three surfaces:
career role bullets, achievements library, and the positioning doc.

Reads the session's messages + the user's current data on each surface,
asks Sonnet 4.6 to propose Add / Refine / Remove changes, and returns
a flat list of proposal dicts ready for the caller to persist to
``coach_extraction_proposals``. The user reviews each one in the
``CoachProposalsReview`` UI per-item — there is intentionally no
automatic write to the underlying tables.

Bypasses ``agents.__init__.call()`` for the same reason
``role_summary_restructurer`` does: this can run from a background trigger
where account-level budget gating + Opus default model are wrong. Uses
Sonnet 4.6 directly. Fails silently to ``[]`` on every error path.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
from anthropic import Anthropic
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.coach_session import CoachSession
from app.models.strategy import MasterCV, PositioningDoc

log = logging.getLogger(__name__)

EXTRACTOR_MODEL = "claude-sonnet-4-6"

# Cooldown after a manual edit during which Refine and Remove proposals
# are demoted to soft suggestions ("FYI" rather than "recommended"). The
# user just intentionally edited this field; don't suggest changing it
# back immediately.
EDIT_COOLDOWN = timedelta(hours=1)

MIN_USER_TURNS = 2

_PARAGRAPH_SEP_REGEX = r"\n\s*\n"

_SYSTEM = """You are an extractor that reads a career-coaching conversation and proposes structured changes to the user's strategy library.

You see:
1. The conversation between the user and the coach.
2. The user's current career roles (id, title, company, summary, current bullet list).
3. The user's current achievements (id, title, metric, role_id link).
4. The user's current positioning doc, split into paragraphs.
5. The user's current master CV slot configurations (slot_1 / slot_2 / slot_3, each with title, target_audience, selected role_ids, and achievement_ids_by_role).

For each item the user discussed, propose changes. Each proposal carries one of three intents — "add", "refine", "remove" — and one of four target surfaces — "career_roles" (per-role bullet), "achievements" (whole achievement row), "positioning_docs" (per-paragraph), "master_cvs" (per-slot configuration).

PER-SURFACE GUIDANCE (the natural shape of each):
- career_roles: refine-dominant. Bullets are scarce real estate (3-6 per role). Replace existing bullets when conversation contradicts or substantially updates them; only add a new bullet for genuinely net-new information.
- achievements: add-dominant. Each achievement is a discrete win. The natural shape is "user mentions a new accomplishment → add it". Only refine if the conversation reveals an existing achievement is materially wrong; only remove if it's actually false.

  Dedup discipline before proposing an add. Before emitting an "add" for an achievement, scan the user's current achievements list (provided in the user prompt) for semantically-overlapping items — same project, same launch, same problem, same metric domain. If you find one:
    * If the new angle is a different facet of the same win (e.g. latency-win vs observability-win on the same database refactor), emit "add" and put the distinguishing detail in rationale — "kept distinct from <existing achievement title> because <Y>". Use the achievement's title (not its UUID) so the rationale reads cleanly to the user. The user accepts/rejects; they own the call.
    * If the new framing is a clearer or more complete version of an existing achievement, emit "refine" against the existing achievement_id instead of "add". Carry the user's new wording.
    * If the conversation only restated something already in the library with no new information, do not propose anything for that item.
  Never block on uncertainty — when in doubt, prefer "add" + an explicit rationale over silently dropping the proposal. The user's accept/reject is the final filter.
- positioning_docs: refine-dominant. Positioning is a single short doc by design — appending creates Frankenstein output. Replace the relevant paragraph when conversation refines the user's positioning; add only when there's a genuinely new dimension (rare).
- master_cvs: refine-only. There are exactly three fixed slots — never propose add or remove. Propose a per-slot reconfiguration ONLY when the conversation has surfaced a clear positioning angle that maps to a CV variant (e.g. "I want to position as an Engineering Manager for this slot"). Pick the roles + per-role achievements that best support that angle. At most one proposal per slot per call (max 3 master_cvs proposals total). Never propose speculatively — if the user hasn't named a direction for a slot, leave it alone.

PROPOSAL SHAPE:

For target="career_roles":
  - field: "summary_bullets"
  - target_id: the role_id
  - target_index: bullet position (refine/remove only; null for add)
  - value: new bullet text (≤120 chars, action-oriented, starts with a verb when possible) for add/refine; null for remove

For target="achievements":
  - field: "achievement"
  - target_id: existing achievement_id (refine/remove); for add, use "00000000-0000-0000-0000-000000000000" as placeholder
  - target_index: null (achievements have no positional index)
  - value: JSON object {"title": str, "context": str|null, "metric": str|null, "skills": list[str], "role_id": uuid|null} for add/refine; null for remove
    - title: ≤300 chars, the headline of the win
    - metric: a concrete number where one was mentioned (e.g. "from 800ms to 320ms")
    - role_id: link to a role from the user's current roles list, if the conversation made the link clear; otherwise null

For target="positioning_docs":
  - field: "content_md"
  - target_id: the positioning_doc_id from input; for add when no doc exists yet, use "00000000-0000-0000-0000-000000000000"
  - target_index: paragraph position (refine/remove only; null for add — append)
  - value: new paragraph text for add/refine; null for remove

For target="master_cvs":
  - intent: "refine" only (never add/remove)
  - field: "configuration"
  - target_id: the master_cv_id from input (one per slot — slot_1 / slot_2 / slot_3)
  - target_index: null
  - value: JSON object {"variant": "slot_1"|"slot_2"|"slot_3", "role_ids": [<role_uuid>, ...], "achievement_ids_by_role": {<role_uuid>: [<achievement_uuid>, ...]}, "rationale": "Why this configuration for this slot"}
    - variant: must match the slot whose master_cv_id is target_id
    - role_ids: a subset of the user's current career_role ids — pick the ones whose history supports the positioning angle. Order matters; CV composer renders them in order.
    - achievement_ids_by_role: every key must appear in role_ids; every achievement UUID must be one of the user's existing achievements with its role_id matching the key.
    - rationale: one sentence explaining the framing (shown to the user before they accept).

Rules — CRITICAL:
- Only propose changes grounded in something the USER actually said in the conversation. Never invent metrics, dates, employers, technologies, or accomplishments.
- Preserve the user's voice, facts, numbers, technologies, proper nouns.
- source_message_index is the 0-based index of the user message the proposal is grounded in.
- rationale is one short sentence explaining why (shown to the user).
- If the conversation has no concrete, applicable changes, return {"proposals": []}. It is correct and expected to return zero proposals for chats that did not produce extractable facts.
- Maximum 8 proposals total per call across all surfaces. Pick the highest-signal ones.

Respond ONLY with JSON in this exact shape:
{
  "proposals": [
    {
      "intent": "add" | "refine" | "remove",
      "target": "career_roles" | "achievements" | "positioning_docs" | "master_cvs",
      "target_id": "<uuid>",
      "target_index": <int> | null,
      "value": <string or JSON object or null>,
      "source_message_index": <int>,
      "rationale": "<one short sentence>"
    }
  ]
}
"""

_ACHIEVEMENT_FIELDS = {"title", "context", "metric", "skills", "role_id"}
_PLACEHOLDER_UUID = "00000000-0000-0000-0000-000000000000"


def _split_paragraphs(content_md: str) -> list[str]:
    """Split a positioning doc into paragraphs on blank-line boundaries.
    Preserves paragraph order; empty paragraphs are dropped so we don't
    propose changes against whitespace."""
    import re
    parts = re.split(_PARAGRAPH_SEP_REGEX, content_md or "")
    return [p.strip() for p in parts if p.strip()]


def _build_user_prompt(
    messages: list[dict],
    roles: list[CareerRole],
    achievements: list[Achievement],
    positioning: PositioningDoc | None,
    master_cvs: list[MasterCV],
) -> str:
    parts: list[str] = ["# Conversation\n"]
    for i, m in enumerate(messages):
        role = m.get("role", "")
        content = m.get("content", "")
        parts.append(f"[{i}] {role}: {content}")

    parts.append("\n# Current career_roles\n")
    if not roles:
        parts.append("(none)")
    for r in roles:
        bullets_block = "\n".join(f"  {idx}. {b}" for idx, b in enumerate(r.summary_bullets or []))
        parts.append(
            f"role_id: {r.id}\n"
            f"title: {r.title}\n"
            f"company: {r.company}\n"
            f"summary: {r.summary or '(empty)'}\n"
            f"current bullets:\n{bullets_block or '  (none)'}\n"
        )

    parts.append("\n# Current achievements\n")
    if not achievements:
        parts.append("(none)")
    for a in achievements:
        skills_str = ", ".join(a.skills) if a.skills else "(none)"
        parts.append(
            f"achievement_id: {a.id}\n"
            f"title: {a.title}\n"
            f"context: {a.context or '(empty)'}\n"
            f"metric: {a.metric or '(empty)'}\n"
            f"skills: {skills_str}\n"
            f"role_id: {a.role_id or '(unlinked)'}\n"
        )

    parts.append("\n# Current positioning_doc\n")
    if positioning is None or not (positioning.content_md or "").strip():
        parts.append("positioning_doc_id: (none — does not exist yet)\n(empty)")
    else:
        paragraphs = _split_paragraphs(positioning.content_md)
        parts.append(f"positioning_doc_id: {positioning.id}\n")
        if not paragraphs:
            parts.append("(empty)")
        for idx, para in enumerate(paragraphs):
            parts.append(f"[paragraph {idx}] {para}")

    parts.append("\n# Current master CV slots\n")
    if not master_cvs:
        parts.append("(none)")
    else:
        for cv in master_cvs:
            title = (cv.title or "").strip() or "(untitled)"
            audience = (cv.target_audience or "").strip() or "(none)"
            role_ids_str = ", ".join(str(rid) for rid in (cv.role_ids or [])) or "(none)"
            ach_map = cv.achievement_ids_by_role or {}
            ach_str = json.dumps(ach_map) if ach_map else "{}"
            parts.append(
                f"master_cv_id: {cv.id}\n"
                f"variant: {cv.variant}\n"
                f"title: {title}\n"
                f"target_audience: {audience}\n"
                f"role_ids: [{role_ids_str}]\n"
                f"achievement_ids_by_role: {ach_str}\n"
            )

    return "\n".join(parts)


def _validate_achievement_json(value) -> dict | None:
    """Coerce a value claimed by the LLM to be an achievement JSON payload
    into a clean dict, or return None if invalid. Defensive against the
    model returning the value as a JSON-encoded string instead of a dict."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, ValueError):
            return None
    if not isinstance(value, dict):
        return None
    title = value.get("title")
    if not isinstance(title, str) or not title.strip():
        return None
    cleaned: dict = {
        "title": title.strip()[:300],
        "context": (value.get("context") or None),
        "metric": (value.get("metric") or None),
        "skills": [],
        "role_id": None,
    }
    skills = value.get("skills")
    if isinstance(skills, list):
        cleaned["skills"] = [str(s).strip()[:80] for s in skills if str(s).strip()][:12]
    role_id = value.get("role_id")
    if role_id and role_id != _PLACEHOLDER_UUID:
        try:
            cleaned["role_id"] = str(UUID(str(role_id)))
        except (ValueError, AttributeError):
            cleaned["role_id"] = None
    return cleaned


def _within_cooldown(now: datetime, edited_at: datetime | None) -> bool:
    if edited_at is None:
        return False
    if edited_at.tzinfo is None:
        edited_at = edited_at.replace(tzinfo=timezone.utc)
    return now - edited_at < EDIT_COOLDOWN


def extract_proposals(
    db: Session,
    account_id: UUID,
    coach_session_id: UUID,
) -> list[dict]:
    """Run the extractor against a coach session. Returns proposal dicts
    spanning all three surfaces, ready for the caller to persist to
    ``coach_extraction_proposals``. Each dict carries ``soft_suggestion``
    (computed against the relevant ``user_edited_at``) and
    ``previous_value`` snapshots so the caller can write rows without
    re-reading the source state.

    Returns ``[]`` on any failure path. Never raises.
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        return []

    session = db.get(CoachSession, coach_session_id)
    if not session or session.account_id != account_id:
        return []

    messages = session.messages or []
    user_turns = sum(1 for m in messages if m.get("role") == "user")
    if user_turns < MIN_USER_TURNS:
        return []

    roles = db.execute(
        select(CareerRole).where(CareerRole.account_id == account_id)
    ).scalars().all()
    achievements = db.execute(
        select(Achievement).where(Achievement.account_id == account_id)
    ).scalars().all()
    positioning = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == account_id)
    ).scalar_one_or_none()
    master_cvs = db.execute(
        select(MasterCV)
        .where(MasterCV.account_id == account_id)
        .order_by(MasterCV.variant)
    ).scalars().all()

    if not roles and not achievements and positioning is None and not master_cvs:
        return []

    role_by_id = {str(r.id): r for r in roles}
    achievement_by_id = {str(a.id): a for a in achievements}
    master_cv_by_id = {str(cv.id): cv for cv in master_cvs}
    positioning_paragraphs = _split_paragraphs(positioning.content_md) if positioning else []

    try:
        client = Anthropic(
            api_key=api_key,
            timeout=httpx.Timeout(connect=5.0, read=60.0, write=5.0, pool=5.0),
        )
        msg = client.messages.create(
            model=EXTRACTOR_MODEL,
            max_tokens=4000,
            system=_SYSTEM,
            messages=[
                {"role": "user", "content": _build_user_prompt(messages, roles, achievements, positioning, master_cvs)}
            ],
        )
        raw = msg.content[0].text if msg.content else "{}"
        raw = raw.strip().strip("`")
        if raw.startswith("json\n"):
            raw = raw[5:]
        data = json.loads(raw)
        raw_proposals = data.get("proposals") or []
        if not isinstance(raw_proposals, list):
            return []
    except Exception:
        log.warning("coach_extractor failed (non-critical)", exc_info=True)
        return []

    now = datetime.now(timezone.utc)
    cleaned: list[dict] = []
    for p in raw_proposals[:8]:
        if not isinstance(p, dict):
            continue
        intent = p.get("intent")
        if intent not in {"add", "refine", "remove"}:
            continue
        target = p.get("target")
        if target not in {"career_roles", "achievements", "positioning_docs", "master_cvs"}:
            continue
        # master_cvs is refine-only — slots are fixed-count, no add/remove.
        if target == "master_cvs" and intent != "refine":
            continue

        source_idx = p.get("source_message_index")
        if not isinstance(source_idx, int):
            source_idx = None
        rationale = (p.get("rationale") or "").strip() or None

        if target == "career_roles":
            entry = _clean_role_proposal(p, role_by_id)
        elif target == "achievements":
            entry = _clean_achievement_proposal(p, achievement_by_id, role_by_id)
        elif target == "positioning_docs":
            entry = _clean_positioning_proposal(p, positioning, positioning_paragraphs)
        else:
            entry = _clean_master_cv_proposal(p, master_cv_by_id, role_by_id, achievement_by_id)

        if entry is None:
            continue

        # Cooldown: Refine and Remove on a recently-edited target are
        # demoted to soft suggestions. Add never overwrites the user's
        # recent intent so it stays a normal proposal.
        soft = False
        if intent in ("refine", "remove"):
            edited_at = entry.pop("_edited_at", None)
            if _within_cooldown(now, edited_at):
                soft = True
        else:
            entry.pop("_edited_at", None)

        entry["intent"] = intent
        entry["source_message_index"] = source_idx
        entry["rationale"] = rationale
        entry["soft_suggestion"] = soft
        cleaned.append(entry)

    return cleaned


def _clean_role_proposal(p: dict, role_by_id: dict[str, CareerRole]) -> dict | None:
    role_id = str(p.get("target_id") or p.get("role_id") or "")
    role = role_by_id.get(role_id)
    if role is None:
        return None
    intent = p["intent"]
    target_index = p.get("target_index")
    value = (p.get("value") or "")
    if isinstance(value, str):
        value = value.strip().lstrip("-•*").strip() or None
        if value:
            value = value[:120]
    else:
        value = None

    if intent == "add":
        if not value:
            return None
        target_index = None
        previous_value = None
    elif intent == "refine":
        if not isinstance(target_index, int) or not value:
            return None
        current = role.summary_bullets or []
        if target_index < 0 or target_index >= len(current):
            return None
        previous_value = current[target_index]
    else:
        if not isinstance(target_index, int):
            return None
        current = role.summary_bullets or []
        if target_index < 0 or target_index >= len(current):
            return None
        previous_value = current[target_index]
        value = None

    return {
        "target_table": "career_roles",
        "target_id": role.id,
        "field": "summary_bullets",
        "target_index": target_index,
        "proposed_value": value,
        "previous_value": previous_value,
        "_edited_at": role.user_edited_at,
    }


def _clean_achievement_proposal(
    p: dict,
    achievement_by_id: dict[str, Achievement],
    role_by_id: dict[str, CareerRole],
) -> dict | None:
    intent = p["intent"]
    target_id_raw = str(p.get("target_id") or "")

    if intent == "add":
        cleaned = _validate_achievement_json(p.get("value"))
        if not cleaned:
            return None
        # Drop role_id if the LLM linked to an unknown role.
        if cleaned["role_id"] and cleaned["role_id"] not in role_by_id:
            cleaned["role_id"] = None
        return {
            "target_table": "achievements",
            "target_id": UUID(_PLACEHOLDER_UUID),
            "field": "achievement",
            "target_index": None,
            "proposed_value": json.dumps(cleaned),
            "previous_value": None,
            "_edited_at": None,
        }

    achievement = achievement_by_id.get(target_id_raw)
    if achievement is None:
        return None

    previous_payload = json.dumps({
        "title": achievement.title,
        "context": achievement.context,
        "metric": achievement.metric,
        "skills": list(achievement.skills or []),
        "role_id": str(achievement.role_id) if achievement.role_id else None,
    })

    if intent == "refine":
        cleaned = _validate_achievement_json(p.get("value"))
        if not cleaned:
            return None
        if cleaned["role_id"] and cleaned["role_id"] not in role_by_id:
            cleaned["role_id"] = None
        return {
            "target_table": "achievements",
            "target_id": achievement.id,
            "field": "achievement",
            "target_index": None,
            "proposed_value": json.dumps(cleaned),
            "previous_value": previous_payload,
            "_edited_at": achievement.user_edited_at,
        }

    # remove
    return {
        "target_table": "achievements",
        "target_id": achievement.id,
        "field": "achievement",
        "target_index": None,
        "proposed_value": None,
        "previous_value": previous_payload,
        "_edited_at": achievement.user_edited_at,
    }


def _clean_positioning_proposal(
    p: dict,
    positioning: PositioningDoc | None,
    paragraphs: list[str],
) -> dict | None:
    intent = p["intent"]
    target_index = p.get("target_index")
    value = (p.get("value") or "")
    if isinstance(value, str):
        value = value.strip() or None
    else:
        value = None

    # The accept handler lazy-creates PositioningDoc when target_id is the
    # placeholder UUID and intent is "add" — supports first-time positioning
    # via coach without requiring the user to visit /strategy first.
    target_id = positioning.id if positioning is not None else UUID(_PLACEHOLDER_UUID)

    if intent == "add":
        if not value:
            return None
        return {
            "target_table": "positioning_docs",
            "target_id": target_id,
            "field": "content_md",
            "target_index": None,
            "proposed_value": value,
            "previous_value": None,
            "_edited_at": positioning.user_edited_at if positioning else None,
        }

    if positioning is None or not paragraphs:
        return None
    if not isinstance(target_index, int) or target_index < 0 or target_index >= len(paragraphs):
        return None

    previous_value = paragraphs[target_index]

    if intent == "refine":
        if not value:
            return None
        return {
            "target_table": "positioning_docs",
            "target_id": target_id,
            "field": "content_md",
            "target_index": target_index,
            "proposed_value": value,
            "previous_value": previous_value,
            "_edited_at": positioning.user_edited_at,
        }

    # remove
    return {
        "target_table": "positioning_docs",
        "target_id": target_id,
        "field": "content_md",
        "target_index": target_index,
        "proposed_value": None,
        "previous_value": previous_value,
        "_edited_at": positioning.user_edited_at,
    }


def _clean_master_cv_proposal(
    p: dict,
    master_cv_by_id: dict[str, MasterCV],
    role_by_id: dict[str, CareerRole],
    achievement_by_id: dict[str, Achievement],
) -> dict | None:
    """Validate a refine-only master_cvs proposal. Returns None on any
    structural issue — the API-layer _validate_cv_configuration runs again
    on accept, but cleaning early avoids persisting obviously-bad rows.
    """
    target_id_raw = str(p.get("target_id") or "")
    cv = master_cv_by_id.get(target_id_raw)
    if cv is None:
        return None

    value = p.get("value")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, ValueError):
            return None
    if not isinstance(value, dict):
        return None

    variant = value.get("variant")
    if variant != cv.variant:
        return None

    role_ids_raw = value.get("role_ids")
    if not isinstance(role_ids_raw, list):
        return None
    role_ids: list[str] = []
    for rid in role_ids_raw:
        try:
            rid_str = str(UUID(str(rid)))
        except (ValueError, AttributeError):
            return None
        if rid_str not in role_by_id:
            return None
        role_ids.append(rid_str)
    if not role_ids:
        return None

    ach_map_raw = value.get("achievement_ids_by_role") or {}
    if not isinstance(ach_map_raw, dict):
        return None
    cleaned_map: dict[str, list[str]] = {}
    role_ids_set = set(role_ids)
    for key, ach_list in ach_map_raw.items():
        if not isinstance(ach_list, list):
            return None
        try:
            key_str = str(UUID(str(key)))
        except (ValueError, AttributeError):
            return None
        if key_str not in role_ids_set:
            return None
        clean_list: list[str] = []
        for aid in ach_list:
            try:
                aid_str = str(UUID(str(aid)))
            except (ValueError, AttributeError):
                return None
            ach = achievement_by_id.get(aid_str)
            if ach is None:
                return None
            if ach.role_id is not None and str(ach.role_id) != key_str:
                return None
            clean_list.append(aid_str)
        cleaned_map[key_str] = clean_list

    rationale = (value.get("rationale") or "").strip() or None

    proposed = json.dumps({
        "variant": cv.variant,
        "role_ids": role_ids,
        "achievement_ids_by_role": cleaned_map,
        "rationale": rationale,
    })
    previous = json.dumps({
        "variant": cv.variant,
        "role_ids": [str(rid) for rid in (cv.role_ids or [])],
        "achievement_ids_by_role": cv.achievement_ids_by_role or {},
        "title": cv.title or "",
        "target_audience": cv.target_audience,
    })

    return {
        "target_table": "master_cvs",
        "target_id": cv.id,
        "field": "configuration",
        "target_index": None,
        "proposed_value": proposed,
        "previous_value": previous,
        # No cooldown: the manual configurator doesn't bump user_edited_at
        # on the master_cv row, and per-slot config edits aren't frequent
        # enough to warrant a hot-edit demotion.
        "_edited_at": None,
    }
