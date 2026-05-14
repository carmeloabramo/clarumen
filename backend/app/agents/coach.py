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
}


def _build_system(
    db: Session,
    profile_id: UUID,
    account_id: UUID | None,
    context: str = "coach",
) -> list[dict]:
    strategy = _strategy_context(db, profile_id)
    blocks: list[dict] = [
        {"type": "text", "text": get_prompt(db, "coach_system")},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    addendum_kind = _CONTEXT_ADDENDUM_KIND.get(context)
    if addendum_kind:
        # Appended after the cached strategy block so the base system + strategy
        # blocks stay byte-stable across contexts and the prompt cache holds.
        blocks.append({"type": "text", "text": get_prompt(db, addendum_kind)})
    directive = _language_directive(_account_interface_language(db, profile_id, account_id=account_id))
    if directive:
        blocks.append({"type": "text", "text": directive})
    return blocks


def coach_turn(
    db: Session,
    profile_id: UUID,
    messages: list[dict[str, str]],
    account_id: UUID | None = None,
    context: str = "coach",
) -> str:
    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    if check_distress(last_user):
        return crisis_message(country_hint="NL")

    system = _build_system(db, profile_id, account_id, context=context)
    reply = call("coach", db, profile_id, system_blocks=system, messages=messages, max_tokens=1000)
    if not reply:
        raise LLMError("Empty coach response")
    return reply


def coach_synthesize(
    db: Session,
    profile_id: UUID,
    messages: list[dict[str, str]],
    account_id: UUID | None = None,
) -> dict:
    synthesis_messages = messages + [{"role": "user", "content": get_prompt(db, "coach_synthesis")}]
    # context is intentionally omitted: synthesis is the strategy-library flow
    # that belongs on the dedicated /coach page. The career_base addendum
    # explicitly tells the coach not to offer synthesis from the floating
    # panel, and a non-default context block here would dilute the
    # synthesis prompt's focus on directions + achievements + positioning.
    system = _build_system(db, profile_id, account_id)
    out = call(
        "coach_synthesize", db, profile_id,
        system_blocks=system,
        messages=synthesis_messages,
        max_tokens=12000,
        thinking_budget=8000,
    )
    return _extract_json(out)
