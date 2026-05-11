from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError
from app.agents import coach as coach_agent
from app.api.deps import current_profile_id, require_active_subscription
from app.db import get_db
from app.models.coach_session import CoachSession

router = APIRouter(prefix="/coach", tags=["coach"])


class CoachSessionOut(BaseModel):
    id: UUID
    phase: str
    focus_notes: str
    messages: list
    synthesis: dict | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StartSessionIn(BaseModel):
    focus_notes: str = ""


class MessageIn(BaseModel):
    content: str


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
    db: Session = Depends(get_db),
) -> CoachSession:
    row = db.execute(
        select(CoachSession)
        .where(CoachSession.profile_id == pid, CoachSession.status == "open")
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
    session = CoachSession(
        id=uuid4(),
        profile_id=pid,
        focus_notes=body.focus_notes,
        messages=[],
        phase="chat",
        status="open",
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
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    session = _get_open_session(db, session_id, pid)
    msgs = list(session.messages)
    msgs.append({"role": "user", "content": body.content})
    try:
        reply = coach_agent.coach_turn(db, pid, msgs)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    msgs.append({"role": "assistant", "content": reply})
    session.messages = msgs
    session.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(session)
    return session


@router.post("/sessions/{session_id}/synthesize", response_model=CoachSessionOut)
def synthesize_session(
    session_id: UUID,
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    session = _get_open_session(db, session_id, pid)
    msgs = list(session.messages)
    try:
        result = coach_agent.coach_synthesize(db, pid, msgs)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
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
