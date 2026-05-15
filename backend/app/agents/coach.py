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
    # 'promotion' will land in Phase 2 → coach_promotion_addendum.
}

# Synthesis prompt routing per context. Default falls through to
# 'coach_synthesis' (the original find-a-direction synthesis). New
# scenarios add an entry here + ship the prompt template via migration.
_SYNTHESIS_KIND_BY_CONTEXT = {
    "coach": "coach_synthesis",
    "career_base": "coach_synthesis",  # career_base reuses the direction synthesis
    "offer_decision": "coach_offer_decision_synthesis",
    # 'promotion' will land in Phase 2 → coach_promotion_synthesis.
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
) -> str:
    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    if check_distress(last_user):
        return crisis_message(country_hint="NL")

    system = _build_system(db, account_id, context=context)
    reply = call("coach", db, account_id, system_blocks=system, messages=messages, max_tokens=1000)
    if not reply:
        raise LLMError("Empty coach response")
    return reply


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
        thinking_budget=8000,
    )
    return _extract_json(out)
