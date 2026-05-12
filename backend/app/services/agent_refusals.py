"""Best-effort refusal logger for agent abuse-prevention telemetry."""
import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.refusal import AgentRefusal

log = logging.getLogger(__name__)


def log_refusal(
    db: Session,
    profile_id: UUID,
    agent: str,
    raw_input: str,
    reason: str,
    classifier_response: dict | None = None,
) -> None:
    """Insert a row in agent_refusals. Wrapped in try/except so a logging
    failure never blocks the refusal flow itself."""
    try:
        db.add(
            AgentRefusal(
                profile_id=profile_id,
                agent=agent,
                raw_input=(raw_input or "")[:4000],
                reason=reason,
                classifier_response=classifier_response,
            )
        )
        db.commit()
    except Exception:
        log.warning("Failed to log agent refusal (non-critical)", exc_info=True)
        try:
            db.rollback()
        except Exception:
            pass
