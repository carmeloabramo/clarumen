from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_profile_id
from app.db import get_db
from app.models.strategy import PersonalityResult

router = APIRouter(prefix="/personality", tags=["personality"])

VALID_TESTS = {"big5", "riasec", "schwartz", "wlcs"}


class PersonalityResultOut(BaseModel):
    test_kind: str
    scores: dict[str, float]
    taken_at: datetime

    model_config = {"from_attributes": True}


class ScoresIn(BaseModel):
    scores: dict[str, float]


@router.get("/results", response_model=list[PersonalityResultOut])
def list_results(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> list[PersonalityResultOut]:
    rows = (
        db.execute(select(PersonalityResult).where(PersonalityResult.profile_id == pid))
        .scalars()
        .all()
    )
    return [PersonalityResultOut(test_kind=r.test_kind, scores=r.scores, taken_at=r.taken_at) for r in rows]


@router.post("/results/{test_kind}", response_model=PersonalityResultOut)
def save_result(
    test_kind: str,
    body: ScoresIn,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> PersonalityResultOut:
    if test_kind not in VALID_TESTS:
        raise HTTPException(status_code=400, detail=f"Unknown test kind '{test_kind}'")
    row = db.execute(
        select(PersonalityResult).where(
            PersonalityResult.profile_id == pid, PersonalityResult.test_kind == test_kind
        )
    ).scalar_one_or_none()
    if row:
        row.scores = body.scores
        row.taken_at = datetime.utcnow()
    else:
        row = PersonalityResult(profile_id=pid, test_kind=test_kind, scores=body.scores)
        db.add(row)
    db.commit()
    db.refresh(row)
    return PersonalityResultOut(test_kind=row.test_kind, scores=row.scores, taken_at=row.taken_at)


@router.delete("/results/{test_kind}", status_code=204)
def delete_result(
    test_kind: str,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.execute(
        select(PersonalityResult).where(
            PersonalityResult.profile_id == pid, PersonalityResult.test_kind == test_kind
        )
    ).scalar_one_or_none()
    if row:
        db.delete(row)
        db.commit()
