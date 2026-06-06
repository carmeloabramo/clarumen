from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_account_id
from app.db import get_db
from app.models.strategy import PersonalityResult

router = APIRouter(prefix="/personality", tags=["personality"])

# Battery v2 split (2026-06-06, supersedes the 2026-05-11 ADR): schwartz
# (PVQ-21, CC BY-NC-ND) and wlcs (Spector, commercial use requires a fee)
# may no longer be ADMINISTERED in a paid product — POST is rejected with
# 410. Stored rows remain readable (GET) and deletable (DELETE): the
# licensing exposure is in administering the items, not in reading a
# user's own saved scores. Phase 2 adds the replacements (wip,
# work_agency) to ACTIVE_TESTS.
ACTIVE_TESTS = {"big5", "riasec", "wip", "work_agency"}
LEGACY_TESTS = {"schwartz", "wlcs"}


class PersonalityResultOut(BaseModel):
    test_kind: str
    scores: dict[str, float]
    taken_at: datetime

    model_config = {"from_attributes": True}


class ScoresIn(BaseModel):
    scores: dict[str, float]


@router.get("/results", response_model=list[PersonalityResultOut])
def list_results(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[PersonalityResultOut]:
    rows = (
        db.execute(select(PersonalityResult).where(PersonalityResult.account_id == aid))
        .scalars()
        .all()
    )
    return [
        PersonalityResultOut(test_kind=r.test_kind, scores=r.scores, taken_at=r.taken_at)
        for r in rows
    ]


@router.post("/results/{test_kind}", response_model=PersonalityResultOut)
def save_result(
    test_kind: str,
    body: ScoresIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> PersonalityResultOut:
    if test_kind in LEGACY_TESTS:
        # 410 Gone, not 400: the kind existed and is deliberately retired.
        raise HTTPException(
            status_code=410,
            detail=f"Test kind '{test_kind}' is retired and can no longer be taken",
        )
    if test_kind not in ACTIVE_TESTS:
        raise HTTPException(status_code=400, detail=f"Unknown test kind '{test_kind}'")
    row = db.execute(
        select(PersonalityResult).where(
            PersonalityResult.account_id == aid, PersonalityResult.test_kind == test_kind
        )
    ).scalar_one_or_none()
    if row:
        row.scores = body.scores
        row.taken_at = datetime.utcnow()
    else:
        row = PersonalityResult(account_id=aid, test_kind=test_kind, scores=body.scores)
        db.add(row)
    db.commit()
    db.refresh(row)
    return PersonalityResultOut(test_kind=row.test_kind, scores=row.scores, taken_at=row.taken_at)


@router.delete("/results/{test_kind}", status_code=204)
def delete_result(
    test_kind: str,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.execute(
        select(PersonalityResult).where(
            PersonalityResult.account_id == aid, PersonalityResult.test_kind == test_kind
        )
    ).scalar_one_or_none()
    if row:
        db.delete(row)
        db.commit()
