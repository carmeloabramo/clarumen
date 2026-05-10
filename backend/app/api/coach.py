from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents import LLMError
from app.agents import coach as coach_agent
from app.api.deps import current_profile_id, require_active_subscription
from app.db import get_db

router = APIRouter(prefix="/coach", tags=["coach"])


class MessageIn(BaseModel):
    role: str
    content: str


class CoachRequest(BaseModel):
    messages: list[MessageIn]
    synthesize: bool = False


class CoachResponse(BaseModel):
    content: str = ""
    is_synthesis: bool = False
    synthesis: dict | None = None


@router.post("/message", response_model=CoachResponse)
def coach_message(
    body: CoachRequest,
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachResponse:
    messages = [m.model_dump() for m in body.messages]
    try:
        if body.synthesize:
            result = coach_agent.coach_synthesize(db, pid, messages)
            return CoachResponse(is_synthesis=True, synthesis=result)
        reply = coach_agent.coach_turn(db, pid, messages)
        return CoachResponse(content=reply)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
