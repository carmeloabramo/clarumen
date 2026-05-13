import csv
import io
from datetime import date, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_account_id, require_admin
from app.db import get_db
from app.models.account import Account
from app.models.feedback import Feedback
from app.models.profile import Profile
from app.services.session import PROFILE_COOKIE_NAME, decode_profile

router = APIRouter(tags=["feedback"])


FeedbackKind = Literal["bug", "idea", "praise", "question"]


class FeedbackIn(BaseModel):
    kind: FeedbackKind
    text: str = Field(..., min_length=1, max_length=1000)
    url: str | None = Field(default=None, max_length=2000)
    contact_email: str | None = Field(default=None, max_length=320)


class FeedbackOut(BaseModel):
    id: UUID
    kind: str
    text: str
    url: str | None
    user_agent: str | None
    contact_email: str | None
    account_email: str | None
    profile_name: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.post("/feedback", status_code=201)
def submit_feedback(
    body: FeedbackIn,
    request: Request,
    account_id: UUID = Depends(current_account_id),
    profile_session: str | None = Cookie(default=None, alias=PROFILE_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> dict:
    profile_id: UUID | None = None
    if profile_session:
        pid_str = decode_profile(profile_session)
        if pid_str:
            try:
                candidate = UUID(pid_str)
                row = db.get(Profile, candidate)
                if row and row.account_id == account_id:
                    profile_id = candidate
            except ValueError:
                pass

    fb = Feedback(
        id=uuid4(),
        account_id=account_id,
        profile_id=profile_id,
        kind=body.kind,
        text=body.text,
        url=body.url,
        user_agent=request.headers.get("user-agent"),
        contact_email=body.contact_email,
    )
    db.add(fb)
    db.commit()

    from app.services.analytics import track
    track(
        "feedback_submitted",
        account_id=account_id,
        profile_id=profile_id,
        properties={"kind": body.kind},
    )

    return {"id": str(fb.id), "ok": True}


def _feedback_with_context(db: Session, limit: int) -> list[FeedbackOut]:
    rows = (
        db.execute(
            select(Feedback)
            .order_by(Feedback.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    account_ids = {r.account_id for r in rows}
    profile_ids = {r.profile_id for r in rows if r.profile_id}
    accounts = {
        a.id: a
        for a in db.execute(select(Account).where(Account.id.in_(account_ids))).scalars().all()
    } if account_ids else {}
    profiles = {
        p.id: p
        for p in db.execute(select(Profile).where(Profile.id.in_(profile_ids))).scalars().all()
    } if profile_ids else {}
    return [
        FeedbackOut(
            id=r.id,
            kind=r.kind,
            text=r.text,
            url=r.url,
            user_agent=r.user_agent,
            contact_email=r.contact_email,
            account_email=accounts.get(r.account_id).email if accounts.get(r.account_id) else None,
            profile_name=profiles.get(r.profile_id).name if r.profile_id and profiles.get(r.profile_id) else None,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/admin/feedback", response_model=list[FeedbackOut])
def list_feedback(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
    limit: int = 200,
) -> list[FeedbackOut]:
    return _feedback_with_context(db, min(max(limit, 1), 500))


@router.delete("/admin/feedback/{feedback_id}", status_code=204)
def delete_feedback(
    feedback_id: UUID,
    admin_profile_id: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    fb = db.get(Feedback, feedback_id)
    if not fb:
        raise HTTPException(status_code=404, detail="Feedback not found")
    db.delete(fb)
    db.commit()

    from app.services.analytics import track
    track(
        "feedback_deleted",
        profile_id=admin_profile_id,
        properties={"feedback_id": str(feedback_id), "kind": fb.kind},
    )


@router.get("/admin/feedback.csv")
def export_feedback_csv(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = _feedback_with_context(db, 10_000)
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "id",
            "created_at",
            "kind",
            "text",
            "url",
            "contact_email",
            "account_email",
            "profile_name",
            "user_agent",
        ],
    )
    writer.writeheader()
    for r in rows:
        writer.writerow({
            "id": str(r.id),
            "created_at": r.created_at.isoformat(),
            "kind": r.kind,
            "text": r.text,
            "url": r.url or "",
            "contact_email": r.contact_email or "",
            "account_email": r.account_email or "",
            "profile_name": r.profile_name or "",
            "user_agent": r.user_agent or "",
        })
    filename = f"clarumen-feedback-{date.today().isoformat()}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
