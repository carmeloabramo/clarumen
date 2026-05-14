from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import BudgetExceeded, LLMError
from app.agents import coach as coach_agent
from app.agents import topic_classifier
from app.api.deps import current_account_id, current_profile_id, require_active_subscription
from app.db import get_db
from app.models.coach_session import CoachSession
from app.services.agent_refusals import log_refusal
from app.services.coach_config import get_coach_config

router = APIRouter(prefix="/coach", tags=["coach"])


_ALLOWED_CONTEXTS = {"coach", "career_base"}


class CoachSessionOut(BaseModel):
    id: UUID
    phase: str
    focus_notes: str
    messages: list
    synthesis: dict | None
    status: str
    context: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StartSessionIn(BaseModel):
    focus_notes: str = ""
    context: str = "coach"


class MessageIn(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


def _get_open_session(db: Session, session_id: UUID, profile_id: UUID) -> CoachSession:
    session = db.get(CoachSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.profile_id != profile_id:
        raise HTTPException(status_code=403, detail="Forbidden")
    return session


@router.get("/sessions/current", response_model=CoachSessionOut)
def get_current_session(
    pid: UUID = Depends(current_profile_id),
    context: str = "coach",
    db: Session = Depends(get_db),
) -> CoachSession:
    if context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {context}")
    row = db.execute(
        select(CoachSession)
        .where(
            CoachSession.profile_id == pid,
            CoachSession.status == "open",
            CoachSession.context == context,
        )
        .order_by(CoachSession.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="No open session")
    return row


@router.post("/sessions", response_model=CoachSessionOut)
def create_session(
    body: StartSessionIn,
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    if body.context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {body.context}")
    session = CoachSession(
        id=uuid4(),
        profile_id=pid,
        focus_notes=body.focus_notes,
        messages=[],
        phase="chat",
        status="open",
        context=body.context,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.post("/sessions/{session_id}/message", response_model=CoachSessionOut)
def send_message(
    session_id: UUID,
    body: MessageIn,
    pid: UUID = Depends(current_profile_id),
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    session = _get_open_session(db, session_id, pid)

    cfg = get_coach_config(db)

    # Layer 4: per-session turn cap (each turn = user + assistant message)
    if len(session.messages) >= cfg.max_turns_per_session * 2:
        log_refusal(db, pid, "coach", body.content, "session_cap")
        raise HTTPException(
            status_code=429,
            detail={
                "code": "session_cap",
                "message": (
                    f"This session has reached {cfg.max_turns_per_session} turns. "
                    "Start a new session to continue."
                ),
            },
        )

    # Layer 2: topic classifier — block off-topic messages before invoking Opus
    verdict = topic_classifier.classify(body.content)
    if not verdict.get("on_topic", True):
        log_refusal(db, pid, "coach", body.content, "off_topic", verdict)
        raise HTTPException(
            status_code=422,
            detail={
                "code": "off_topic",
                "reason": verdict.get("reason", "outside career scope"),
                "message": (
                    "I can only help with career, work, and professional development topics. "
                    "Try asking about your CV, a job, your direction, or interview prep."
                ),
            },
        )

    msgs = list(session.messages)
    msgs.append({"role": "user", "content": body.content})
    try:
        reply = coach_agent.coach_turn(db, pid, msgs, account_id=aid, context=session.context)
    except BudgetExceeded as e:
        log_refusal(db, pid, "coach", body.content, "budget_exceeded")
        raise HTTPException(
            status_code=429,
            detail={"code": "budget_exceeded", "scope": e.scope, "message": str(e)},
        )
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    msgs.append({"role": "assistant", "content": reply})
    session.messages = msgs
    session.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(session)

    from app.services.analytics import track
    # Each turn appends 2 messages (user + assistant). Integer division
    # gives the turn count after this exchange completed.
    track(
        "coach_message_sent",
        account_id=aid,
        profile_id=pid,
        properties={"turn_count_after": len(session.messages) // 2},
    )

    return session


@router.post("/sessions/{session_id}/synthesize", response_model=CoachSessionOut)
def synthesize_session(
    session_id: UUID,
    pid: UUID = Depends(current_profile_id),
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    session = _get_open_session(db, session_id, pid)
    msgs = list(session.messages)
    try:
        result = coach_agent.coach_synthesize(db, pid, msgs, account_id=aid)
    except BudgetExceeded as e:
        log_refusal(db, pid, "coach", "<synthesize>", "budget_exceeded")
        raise HTTPException(
            status_code=429,
            detail={"code": "budget_exceeded", "scope": e.scope, "message": str(e)},
        )
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if isinstance(result, dict) and result.get("error") == "insufficient_depth":
        raise HTTPException(
            status_code=400,
            detail={
                "code": "insufficient_depth",
                "message": "Not enough of your own words yet for a grounded synthesis. Keep chatting — the coach will pull a synthesis together once you've shared a concrete energiser, drain, and constraint.",
            },
        )
    session.synthesis = result
    session.phase = "synthesis"
    session.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(session)
    return session


@router.post("/sessions/{session_id}/close")
def close_session(
    session_id: UUID,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> dict:
    session = _get_open_session(db, session_id, pid)
    session.status = "closed"
    session.updated_at = datetime.utcnow()
    db.commit()
    return {"ok": True}
