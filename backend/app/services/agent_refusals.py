"""Best-effort refusal logger for agent abuse-prevention telemetry."""
import html
import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.refusal import AgentRefusal

log = logging.getLogger(__name__)


def log_refusal(
    db: Session,
    account_id: UUID,
    agent: str,
    raw_input: str,
    reason: str,
    classifier_response: dict | None = None,
    *,
    coach_session_id: UUID | None = None,
    prior_assistant_turn: str | None = None,
) -> None:
    """Insert a row in agent_refusals. Wrapped in try/except so a logging
    failure never blocks the refusal flow itself.

    Pre-launch security audit P0 #14: `raw_input` carries user-controlled
    text. The admin viewer that surfaces these rows hasn't been built yet,
    but whoever builds it inherits a stored-XSS vector if they render
    `raw_input` as HTML/markdown. We HTML-escape at write time so the
    persisted value is rendering-safe regardless of how the viewer is
    later wired. Escaping at write costs nothing for telemetry queries
    (the values are pattern-spotting fodder, not lossless audit) and
    eliminates the XSS surface before the viewer is built.

    `coach_session_id` + `prior_assistant_turn` (migration 0171) are the
    coach-context capture: the off-topic moderation label feeds the topic
    classifier eval, whose format is `(prior, user, expected)`. Both are
    optional so non-coach callers are unchanged; `prior_assistant_turn` is
    HTML-escaped like `raw_input` for the same reason.
    """
    safe_input = html.escape((raw_input or "")[:4000], quote=True)
    safe_prior = (
        html.escape(prior_assistant_turn[:4000], quote=True)
        if prior_assistant_turn
        else None
    )
    try:
        db.add(
            AgentRefusal(
                account_id=account_id,
                agent=agent,
                raw_input=safe_input,
                reason=reason,
                classifier_response=classifier_response,
                coach_session_id=coach_session_id,
                prior_assistant_turn=safe_prior,
            )
        )
        db.commit()
    except Exception:
        log.warning("Failed to log agent refusal (non-critical)", exc_info=True)
        try:
            db.rollback()
        except Exception:
            pass
