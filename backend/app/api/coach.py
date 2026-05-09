from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import current_profile_id
from app.db import get_db
from app.services import llm
from app.services.llm import LLMError

router = APIRouter(prefix="/coach", tags=["coach"])


class MessageIn(BaseModel):
    role: str
    content: str


class CoachRequest(BaseModel):
    cv_text: str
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
    db: Session = Depends(get_db),
) -> CoachResponse:
    client = llm._client(db, pid)
    messages = [m.model_dump() for m in body.messages]
    try:
        if body.synthesize:
            result = llm.coach_synthesize(client, body.cv_text, messages)
            return CoachResponse(is_synthesis=True, synthesis=result)
        reply = llm.coach_turn(client, body.cv_text, messages)
        return CoachResponse(content=reply)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
