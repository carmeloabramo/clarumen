"""Extract structured role-bullet proposals from a coach session.

Reads the session's conversation messages + the user's current
career_roles, asks Sonnet 4.6 to propose Add / Refine / Remove changes
to summary_bullets, and returns them. The caller (coach API) persists
the proposals to coach_extraction_proposals for the user to review
per-item — there is intentionally no automatic write to career_roles.

Bypasses agents.__init__.call() for the same reason
role_summary_restructurer does: this can run from a background trigger
where account-level budget gating + Opus default model are wrong. Uses
Sonnet 4.6 directly. Fails silently to [] on every error path.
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

from app.models.career_role import CareerRole
from app.models.coach_session import CoachSession

log = logging.getLogger(__name__)

EXTRACTOR_MODEL = "claude-sonnet-4-6"

# Cooldown after a manual edit during which Refine and Remove proposals
# are demoted to soft suggestions ("FYI" rather than "recommended"). The
# user just intentionally edited this field; don't suggest changing it
# back immediately.
EDIT_COOLDOWN = timedelta(hours=1)

MIN_USER_TURNS = 2

_SYSTEM = """You are an extractor that reads a career-coaching conversation and proposes structured changes to the user's career roles.

You see:
1. The conversation between the user and the coach.
2. A list of the user's current roles, each with id, title, company, summary prose, and current bullet list.

For each role the user discussed in the conversation, propose changes to that role's summary_bullets. Each proposal has one of three intents:

- "add": net-new information from the conversation that is not in any current bullet. Propose a new bullet (≤120 chars, action-oriented, starts with a verb when possible). Set target_index to null.
- "refine": the conversation contradicts or substantially updates an existing bullet. Propose replacing it. Set target_index to the 0-based position of the bullet being replaced.
- "remove": the conversation reveals an existing bullet is no longer accurate (e.g. user says they never finished something currently listed as done). Set target_index, leave proposed_value as null.

Rules — CRITICAL:
- Only propose changes grounded in something the USER actually said in the conversation. Never invent.
- Preserve the user's voice, facts, numbers, technologies, proper nouns.
- Each proposal must reference a specific role_id from the input.
- source_message_index is the 0-based index of the user message the proposal is grounded in.
- rationale is one short sentence explaining why (shown to the user).
- If the conversation has no concrete, applicable changes, return {"proposals": []}. It is correct and expected to return zero proposals for chats that did not produce extractable role facts.
- Maximum 6 proposals per call. Pick the highest-signal ones.

Respond ONLY with JSON in this exact shape:
{
  "proposals": [
    {
      "intent": "add" | "refine" | "remove",
      "role_id": "<uuid>",
      "field": "summary_bullets",
      "target_index": <int> | null,
      "value": "<new bullet text>" | null,
      "source_message_index": <int>,
      "rationale": "<one short sentence>"
    }
  ]
}
"""


def _build_user_prompt(messages: list[dict], roles: list[CareerRole]) -> str:
    parts: list[str] = ["# Conversation\n"]
    for i, m in enumerate(messages):
        role = m.get("role", "")
        content = m.get("content", "")
        parts.append(f"[{i}] {role}: {content}")
    parts.append("\n# Current roles\n")
    for r in roles:
        bullets_block = "\n".join(f"  {idx}. {b}" for idx, b in enumerate(r.summary_bullets or []))
        parts.append(
            f"role_id: {r.id}\n"
            f"title: {r.title}\n"
            f"company: {r.company}\n"
            f"summary: {r.summary or '(empty)'}\n"
            f"current bullets:\n{bullets_block or '  (none)'}\n"
        )
    return "\n".join(parts)


def extract_role_proposals(
    db: Session,
    account_id: UUID,
    coach_session_id: UUID,
) -> list[dict]:
    """Run the extractor against a coach session. Returns a list of proposal
    dicts ready for the caller to persist to coach_extraction_proposals.
    Each dict carries soft_suggestion (computed here against the role's
    user_edited_at) and previous_value (snapshotted from the current bullet)
    so the caller can write rows without re-reading the role state.

    Returns [] on any failure path. Never raises.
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
    if not roles:
        return []

    role_by_id = {str(r.id): r for r in roles}

    try:
        client = Anthropic(
            api_key=api_key,
            timeout=httpx.Timeout(connect=5.0, read=45.0, write=5.0, pool=5.0),
        )
        msg = client.messages.create(
            model=EXTRACTOR_MODEL,
            max_tokens=2000,
            system=_SYSTEM,
            messages=[
                {"role": "user", "content": _build_user_prompt(messages, roles)}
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
    for p in raw_proposals[:6]:
        if not isinstance(p, dict):
            continue
        intent = p.get("intent")
        if intent not in {"add", "refine", "remove"}:
            continue
        role_id = str(p.get("role_id", ""))
        role = role_by_id.get(role_id)
        if role is None:
            continue
        target_index = p.get("target_index")
        value = (p.get("value") or "").strip() or None
        if value:
            value = value.lstrip("-•*").strip()[:120]

        # Validate intent-specific shape
        if intent == "add":
            if not value:
                continue
            target_index = None
            previous_value = None
        elif intent == "refine":
            if not isinstance(target_index, int) or not value:
                continue
            current = role.summary_bullets or []
            if target_index < 0 or target_index >= len(current):
                continue
            previous_value = current[target_index]
        else:  # remove
            if not isinstance(target_index, int):
                continue
            current = role.summary_bullets or []
            if target_index < 0 or target_index >= len(current):
                continue
            previous_value = current[target_index]
            value = None

        # Cooldown: Refine and Remove on a recently-edited role are demoted
        # to soft suggestions. Add is always a normal proposal — appending
        # never overwrites the user's recent intent.
        soft = False
        if intent in ("refine", "remove") and role.user_edited_at is not None:
            edited_at = role.user_edited_at
            if edited_at.tzinfo is None:
                edited_at = edited_at.replace(tzinfo=timezone.utc)
            if now - edited_at < EDIT_COOLDOWN:
                soft = True

        source_idx = p.get("source_message_index")
        if not isinstance(source_idx, int):
            source_idx = None

        rationale = (p.get("rationale") or "").strip() or None

        cleaned.append(
            {
                "target_table": "career_roles",
                "target_id": role.id,
                "field": "summary_bullets",
                "intent": intent,
                "target_index": target_index,
                "proposed_value": value,
                "previous_value": previous_value,
                "source_message_index": source_idx,
                "rationale": rationale,
                "soft_suggestion": soft,
            }
        )

    return cleaned
