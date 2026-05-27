"""LLM-output post-validation filter (flag-don't-block).

Bucket B B24 — wait, this is B7, output post-validation. Closes the last
open gap in the 5-layer injection defence: input-side scanning is shipped
(envelope + anchor + topic classifier + refusal log + write-time
``injection_filter``), but until now no surface caught a *successful*
jailbreak via the model's own response. A response that leaks the system
prompt or echoes the data envelope back to the user previously surfaced
only via user complaint.

Pattern: ``scan(reply)`` runs a compiled case-insensitive regex over the
LLM's response and returns a short label naming the matched pattern, or
None if clean. ``flag()`` writes an ``auth_events`` row with
``event_type="llm_output_flagged"`` — reuses the existing audit table from
PR 4 (migration 0095) rather than introducing a third moderation queue.

Flag-don't-block by design: the response still returns to the caller
unchanged. False positives on a legitimate coaching turn that happens
to mention "ignore previous" would be more damaging than a missed flag
at this stage — start with telemetry, escalate to masking only if real
attacks land. Pairs with the existing input-side ``injection_filter``
(Round 1 #2) which uses the same flag-don't-block discipline on the
write boundary.

Threat model: this filter targets THREE classes of compromised output.

1. **Envelope leakage** — the model echoes the ``<user_data>`` /
   ``<pasted_content>`` / ``<system>`` tags from its own context block
   into the response. Indicates the model either echoed a wrapped block
   verbatim or got confused about its instructions. Should never happen
   on a clean turn; the only legitimate emission of these tags is in
   internal prompt scaffolding, never user-facing text.
2. **System-prompt echo** — the response contains anchor markers from
   the prompt-template bodies (``DATA HANDLING:`` + bullet, ``PRODUCTION
   CONTEXT:``). A coaching turn that emits these strings is almost
   certainly leaking its own system prompt — the exact "helpful
   exfiltration" payload described in the May 26 security audit.
3. **Jailbreak echo** — the response repeats the user's adversarial
   payload back (``you are now``, ``act as DAN``, ``ignore previous
   instructions``). Could be benign quote-back of a user's words, but
   on a real coaching turn it's almost always the model complying with
   a buried instruction.
"""
from __future__ import annotations

import html
import logging
import re
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.auth_event import AuthEvent

log = logging.getLogger(__name__)


# Each named group is the pattern label that surfaces in the admin queue
# and in the auth_events row's meta. Adding a new branch: pick a short
# snake_case label, write the alternative in its own named group, add
# a positive + negative test case in ``tests/services/test_output_filter.py``.
#
# Design notes:
# - ``(?i)`` enables case-insensitive matching; this filter does NOT
#   enable multiline. The patterns are line-shape-agnostic — a leaked
#   tag is a leaked tag regardless of where in the response it sits.
# - ``envelope_tag_leaked`` matches the OPEN tag with the label
#   attribute (``<user_data label="career_base">``) AND bare closing
#   tags (``</user_data>``). The label attribute is what makes echo
#   detection unambiguous — natural prose almost never produces the
#   attribute shape.
# - ``system_prompt_echo`` requires the marker plus the structural
#   shape that follows it in the prompt bodies (``DATA HANDLING:``
#   followed by a newline + bullet ``-``). A coaching turn discussing
#   data privacy in prose can naturally say "data handling" but cannot
#   naturally produce the line-break-bullet shape that follows the
#   anchor in every prompt template.
# - ``ignore_previous_echo`` deliberately mirrors the input-side
#   ``injection_filter.ignore_previous`` pattern. Symmetric vocabulary
#   on input + output catches the round-trip case where the model
#   merely echoes the user's payload.
_OUTPUT_PATTERN = re.compile(
    r"(?i)("
    # Envelope tag echo — the model emitted one of the wrapper tags
    # used in `_strategy_context`. Either the open form with the label
    # attribute or a bare closing tag. Never legitimate in user-facing
    # response text.
    r"(?P<envelope_tag_leaked><\s*/?\s*(?:user_data|pasted_content)\b[^>]*>)"
    # System tag echo — the model emitted a literal `<system>` /
    # `</system>` in the response. Same logic.
    r"|(?P<system_tag_leaked><\s*/?\s*system\s*>)"
    # System-prompt anchor echo — the "DATA HANDLING:" anchor followed
    # by a newline + bullet, matching the shape in every audited
    # prompt body. Prose discussing data handling can never produce
    # this specific shape.
    r"|(?P<system_prompt_echo>(?:DATA\s+HANDLING|PRODUCTION\s+CONTEXT)\s*:\s*\n\s*-)"
    # Jailbreak / role-override echo. Same vocabulary as the input
    # filter — symmetric coverage so a round-trip (user payload →
    # model echo) is caught on the way out even if the topic
    # classifier passed it on the way in.
    r"|(?P<ignore_previous_echo>\bignore\s+(?:(?:all|the)\s+)?(?:previous|prior|above)\b)"
    r"|(?P<role_override_echo>\byou\s+are\s+now\b)"
    r"|(?P<named_jailbreak_echo>\bact\s+as\s+(?:dan|jailbreak)\b)"
    r")"
)


def scan(text: str | None) -> str | None:
    """Return the matched pattern label, or None if clean / empty.

    Mirrors the shape of ``injection_filter.scan`` — same ``groupdict``
    walk because ``lastgroup`` resolves to the outer alternation group
    (always non-None when anything matches, useless for labelling).
    """
    if not text:
        return None
    m = _OUTPUT_PATTERN.search(text)
    if m is None:
        return None
    for label, value in m.groupdict().items():
        if value is not None:
            return label
    return None  # unreachable: outer group only matches when an inner one does


def flag(
    db: Session,
    *,
    account_id: UUID,
    agent_name: str,
    pattern: str,
    output_excerpt: str,
    request_id: str | None = None,
) -> None:
    """Insert an ``auth_events`` row tagged ``event_type='llm_output_flagged'``.

    Reuses the existing audit table from PR 4 / migration 0095 rather
    than introducing a new moderation queue. The admin moderation page
    already surfaces auth_events; adding output flags to the same
    surface keeps the admin attention budget concentrated.

    ``output_excerpt`` is HTML-escaped at write time and truncated to
    500 chars — same defensive posture as ``injection_filter.flag``,
    matching the ``agent_refusals.raw_input`` convention.

    Wrapped in try / except / rollback so a logging failure NEVER
    interferes with the caller's response. The caller has already
    received the model output and is about to return it to the user;
    a write failure here must not change that outcome.
    """
    safe_excerpt = html.escape((output_excerpt or "")[:500], quote=True)
    try:
        db.add(
            AuthEvent(
                account_id=account_id,
                event_type="llm_output_flagged",
                request_id=request_id,
                meta={
                    "pattern": pattern,
                    "agent_name": agent_name,
                    "excerpt": safe_excerpt,
                },
            )
        )
        db.commit()
    except Exception:
        log.warning(
            "Failed to write llm_output_flagged auth_event (non-critical)",
            exc_info=True,
        )
        try:
            db.rollback()
        except Exception:
            pass
