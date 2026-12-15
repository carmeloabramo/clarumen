import logging
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_interface_language,
    _extract_json,
    _language_directive,
    _strategy_context,
    _wrap_pasted,
    call_json,
    get_prompt,
)
from app.schemas.assessment import Assessment, ValidationError

log = logging.getLogger(__name__)

# Output ceiling for the assessment JSON. Raised 8k → 16k (2026-08-20).
#
# Why: truncation here is total loss, not degradation. The assessor returns
# a single JSON object, so a response cut off mid-string fails `_extract_json`
# entirely and costs a full retry (~2 min, ~12c) rather than yielding partial
# output. Production data: 16 of 146 calls (11%) hit the old 8k cap, 6 of 21
# in August alone, with mean output climbing 4.3k (May) → 6.6k (Aug). A cap
# is not an allocation — billing follows tokens actually generated — so a
# generous ceiling is strictly cheaper than one that forces retries.
#
# The two reasons migration 0058 lowered this to 8k are both obsolete:
#   1. "synchronous-endpoint latency risk behind the reverse proxy" —
#      assess_job is now reached only via services/assessment_runner.py from
#      the background worker; api/jobs.py merely enqueues. No HTTP request is
#      held open, so request-timeout pressure no longer applies.
#   2. "paired with 0058 dropping thinking_effort medium → low" — migration
#      0059 already reverted that to 'medium', so the pairing no longer holds.
_MAX_TOKENS = 16000


# Fields the assessment copies from the candidate's documents. They keep the
# source language so the quote still matches the CV it came from.
ASSESSOR_VERBATIM = ["`evidence[].quote` (copied from the candidate's document)"]


class AssessmentSchemaError(LLMError):
    """The reply parsed but does not match the `Assessment` schema."""


_TOP_LEVEL_KEYS = ("overall", "matches", "gaps", "hidden_signals", "energy_alignment")


def _find_and_pop(node: Any, key: str) -> tuple[bool, Any]:
    """Remove `key` from the first dict below `node` (depth-first) that has
    it, and return (found, value)."""
    if isinstance(node, dict):
        if key in node:
            return True, node.pop(key)
        children = list(node.values())
    elif isinstance(node, list):
        children = node
    else:
        return False, None
    for child in children:
        found, value = _find_and_pop(child, key)
        if found:
            return True, value
    return False, None


def _lift_misplaced_keys(data: dict) -> list[str]:
    """Move top-level assessment keys the model nested one level too deep
    back to the top. Returns the keys moved.

    Sonnet 5.5 sometimes leaves out one `}` (after an `evidence` list, or
    after `overall`), so every key that follows lands inside the previous
    object: `energy_alignment` inside the last match, or `matches`/`gaps`
    inside `overall`. The JSON still parses (once the missing closer is
    appended) but fails validation, and the whole assessment was lost
    (job f63f37fc, 2026-12-15). Only keys missing at the top are moved, so a
    well-formed reply is never touched."""
    moved = []
    for key in _TOP_LEVEL_KEYS:
        if key in data:
            continue
        found, value = _find_and_pop(
            {k: v for k, v in data.items() if k in _TOP_LEVEL_KEYS}, key
        )
        if found:
            data[key] = value
            moved.append(key)
    return moved


def parse_assessment(text: str) -> dict:
    """The assessor reply as a dict that passes the `Assessment` schema.

    Raises `LLMError` when it doesn't, so `call_json` spends its one retry on
    a reply that would fail validation too, not only on unparseable JSON
    (before this, a schema failure after a parse retry failed the job)."""
    data = _extract_json(text, repair=True, close_open=True)
    if not isinstance(data, dict):
        raise AssessmentSchemaError("Assessment is not a JSON object")
    moved = _lift_misplaced_keys(data)
    if moved:
        log.warning("assessor reply had misplaced keys, lifted to top level: %s", moved)
    try:
        Assessment.model_validate(data)
    except ValidationError as e:
        log.warning("assessor reply failed schema validation: %s", e)
        raise AssessmentSchemaError(f"Assessment schema invalid: {e.error_count()} errors") from e
    return data


def assess_job(
    db: Session,
    account_id: UUID,
    job_text: str,
    *,
    effort_override: str | None = None,
) -> dict:
    prompt = get_prompt(db, "assessment")
    strategy = _strategy_context(db, account_id, include_mood=False)
    system: list[dict] = [
        {"type": "text", "text": prompt},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(
        _account_interface_language(db, account_id), keep_original=ASSESSOR_VERBATIM
    )
    if directive:
        system.append({"type": "text", "text": directive})
    jd_block = _wrap_pasted("job_ad", job_text)
    return call_json(
        "assessor", db, account_id,
        system_blocks=system,
        user_text=f"# Job ad\n\n{jd_block}",
        max_tokens=_MAX_TOKENS,
        prompt_kind="assessment",
        effort_override=effort_override,
        parse=parse_assessment,
    )
