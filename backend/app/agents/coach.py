from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import LLMError, _extract_json, _prompt, _strategy_context, call
from app.agents.safety import check_distress, crisis_message


def coach_turn(db: Session, profile_id: UUID, messages: list[dict[str, str]]) -> str:
    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    if check_distress(last_user):
        return crisis_message(country_hint="NL")

    strategy = _strategy_context(db, profile_id)
    system = [
        {"type": "text", "text": _prompt(db, "coach_system")},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    reply = call("coach", db, profile_id, system_blocks=system, messages=messages, max_tokens=1000)
    if not reply:
        raise LLMError("Empty coach response")
    return reply


def coach_synthesize(db: Session, profile_id: UUID, messages: list[dict[str, str]]) -> dict:
    strategy = _strategy_context(db, profile_id)
    synthesis_messages = messages + [{"role": "user", "content": _prompt(db, "coach_synthesis")}]
    system = [
        {"type": "text", "text": _prompt(db, "coach_system")},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    out = call(
        "coach_synthesize", db, profile_id,
        system_blocks=system,
        messages=synthesis_messages,
        max_tokens=12000,
        thinking_budget=8000,
    )
    return _extract_json(out)
