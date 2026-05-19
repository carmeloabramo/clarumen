import re
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_interface_language,
    _extract_json,
    _language_directive,
    _strategy_context,
    call,
    get_prompt,
)
from app.agents.safety import check_distress, crisis_message

_CONTEXT_ADDENDUM_KIND = {
    "career_base": "coach_career_base_addendum",
    "offer_decision": "coach_offer_decision_addendum",
    "promotion": "coach_promotion_addendum",
}

# GROW stages the visible-scaffolding strip lights up. `other` is the
# escape hatch the prompt uses for scope refusals, crisis handoffs,
# factual-claim deferrals, and CV-honesty reframes — i.e. turns that
# are not GROW-stage moves. The frontend greys all four chips on `other`.
_STAGE_LABELS: frozenset[str] = frozenset({"goal", "reality", "options", "will", "other"})
_STAGE_SENTINEL_RE = re.compile(
    r"\s*<<\s*stage\s*:\s*(goal|reality|options|will|other)\s*>>\s*\Z",
    re.IGNORECASE,
)


def parse_stage_sentinel(reply: str) -> tuple[str, str]:
    """Strip the trailing ``<<stage:LABEL>>`` line emitted by the coach
    prompt (v4, migration 0063) and return ``(clean_reply, stage)``.

    Falls back to ``stage='other'`` when the sentinel is missing or
    malformed — covers (a) the crisis-handoff branch in ``coach_turn``
    which bypasses the LLM, (b) prompt-version rollback to v3 via the
    admin panel, and (c) any LLM turn that forgets the instruction.
    Returning a sentinel-free reply in every case keeps the UI from
    leaking the marker to users even if the prompt is reverted.
    """
    m = _STAGE_SENTINEL_RE.search(reply)
    if not m:
        return reply, "other"
    stage = m.group(1).lower()
    if stage not in _STAGE_LABELS:
        return reply, "other"
    return reply[: m.start()].rstrip(), stage


# Synthesis prompt routing per context. Default falls through to
# 'coach_synthesis' (the original find-a-direction synthesis). New
# scenarios add an entry here + ship the prompt template via migration.
_SYNTHESIS_KIND_BY_CONTEXT = {
    "coach": "coach_synthesis",
    "career_base": "coach_synthesis",  # career_base reuses the direction synthesis
    "offer_decision": "coach_offer_decision_synthesis",
    "promotion": "coach_promotion_synthesis",
}


def _build_system(
    db: Session,
    account_id: UUID,
    context: str = "coach",
) -> list[dict]:
    strategy = _strategy_context(db, account_id)
    blocks: list[dict] = [
        {"type": "text", "text": get_prompt(db, "coach_system")},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    addendum_kind = _CONTEXT_ADDENDUM_KIND.get(context)
    if addendum_kind:
        # Appended after the cached strategy block so the base system + strategy
        # blocks stay byte-stable across contexts and the prompt cache holds.
        blocks.append({"type": "text", "text": get_prompt(db, addendum_kind)})
    directive = _language_directive(_account_interface_language(db, account_id))
    if directive:
        blocks.append({"type": "text", "text": directive})
    return blocks


def coach_turn(
    db: Session,
    account_id: UUID,
    messages: list[dict[str, str]],
    context: str = "coach",
) -> tuple[str, str]:
    # Distress detection: pass the last 3 user turns concatenated, not just
    # the latest one. Distress trajectory often emerges across turns ("I'm
    # fine" → "actually I haven't slept" → "what's the point") and the
    # classifier needs the trajectory, not only the latest line.
    # `m["content"]` can legitimately be None on tool-result messages per the
    # Anthropic SDK contract, so narrow to str before the join below — an
    # un-guarded join would raise TypeError before the `if distress_input`
    # short-circuit had a chance to fire.
    recent_user_turns = [
        m["content"]
        for m in messages
        if m["role"] == "user" and isinstance(m.get("content"), str)
    ][-3:]
    distress_input = "\n\n---\n\n".join(recent_user_turns)
    if distress_input and check_distress(distress_input):
        # Localize the crisis handoff to the user's interface language. The
        # template body + the helpline list are both in their language;
        # `findahelpline.com` is woven in as the global fallback. The
        # response bypasses the LLM (and therefore the `_language_directive`
        # system block), so safety.py owns the localization map.
        # Crisis turns are not GROW moves — the strip greys out via 'other'.
        return crisis_message(language=_account_interface_language(db, account_id)), "other"

    system = _build_system(db, account_id, context=context)
    reply = call("coach", db, account_id, system_blocks=system, messages=messages, max_tokens=1000, prompt_kind="coach_system")
    if not reply:
        raise LLMError("Empty coach response")
    return parse_stage_sentinel(reply)


def coach_synthesize(
    db: Session,
    account_id: UUID,
    messages: list[dict[str, str]],
    context: str = "coach",
) -> dict:
    """Run synthesis for a coach session. Dispatches to the right
    synthesis prompt + system block by context. The original "find a
    direction" flow keeps its behaviour (context='coach' or
    'career_base' both route to coach_synthesis); offer_decision +
    future promotion get their own synthesis prompts that produce a
    different JSON shape — frontend dispatches on the discriminator
    (coach_sessions.synthesis_kind, set by the API caller).
    """
    synthesis_kind = _SYNTHESIS_KIND_BY_CONTEXT.get(context, "coach_synthesis")
    synthesis_messages = messages + [{"role": "user", "content": get_prompt(db, synthesis_kind)}]
    # The system block carries the per-context addendum so the synthesis
    # prompt operates against the right framing (e.g. offer_decision
    # synthesis must NOT receive the direction-discovery base addendum).
    system = _build_system(db, account_id, context=context)
    out = call(
        "coach_synthesize", db, account_id,
        system_blocks=system,
        messages=synthesis_messages,
        max_tokens=12000,
        prompt_kind=synthesis_kind,
    )
    return _extract_json(out)
