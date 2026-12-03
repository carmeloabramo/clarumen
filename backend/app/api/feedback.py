import csv
import io
from datetime import date, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_account_id, require_admin
from app.db import get_db
from app.models.account import Account
from app.models.feedback import Feedback
from app.services.analytics import track
from app.services.url_safety import safe_link_or_path

router = APIRouter(tags=["feedback"])

# Defensive ceiling on the CSV export. Loads every row into memory before
# streaming so don't let it grow without bound. At current scale (one user
# pre-launch) the export is tens of rows; this cap exists so the route
# stays bounded even if feedback volume eventually grows by 1000x. If we
# ever cross ~5k rows, switch to a chunked yielding pattern instead of
# raising the ceiling further.
_CSV_EXPORT_MAX_ROWS = 10_000


FeedbackKind = Literal["bug", "idea", "praise", "question"]


class FeedbackIn(BaseModel):
    kind: FeedbackKind
    text: str = Field(..., min_length=1, max_length=1000)
    url: str | None = Field(default=None, max_length=2000)
    contact_email: str | None = Field(default=None, max_length=320)

    @field_validator("url")
    @classmethod
    def _url_is_link_safe(cls, v: str | None) -> str | None:
        # Rendered as an <a href> on /admin/feedback — a `javascript:` value
        # here was stored XSS against the admin. Keep only what the dialog
        # legitimately sends (a same-site path) or a plain http(s) URL.
        return safe_link_or_path(v)


class FeedbackOut(BaseModel):
    id: UUID
    kind: str
    text: str
    url: str | None
    user_agent: str | None
    contact_email: str | None
    account_email: str | None
    account_name: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.post("/feedback", status_code=201)
def submit_feedback(
    body: FeedbackIn,
    request: Request,
    account_id: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    fb = Feedback(
        id=uuid4(),
        account_id=account_id,
        kind=body.kind,
        text=body.text,
        url=body.url,
        user_agent=request.headers.get("user-agent"),
        contact_email=body.contact_email,
    )
    db.add(fb)
    db.commit()

    track(
        "feedback_submitted",
        account_id=account_id,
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
    accounts = {
        a.id: a
        for a in db.execute(select(Account).where(Account.id.in_(account_ids))).scalars().all()
    } if account_ids else {}
    return [
        FeedbackOut(
            id=r.id,
            kind=r.kind,
            text=r.text,
            url=r.url,
            user_agent=r.user_agent,
            contact_email=r.contact_email,
            account_email=accounts.get(r.account_id).email if accounts.get(r.account_id) else None,
            account_name=(
                accounts.get(r.account_id).name if accounts.get(r.account_id) else None
            )
            or None,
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
    admin_account_id: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    fb = db.get(Feedback, feedback_id)
    if not fb:
        raise HTTPException(status_code=404, detail="Feedback not found")
    kind = fb.kind
    db.delete(fb)
    db.commit()

    track(
        "feedback_deleted",
        account_id=admin_account_id,
        properties={"feedback_id": str(feedback_id), "kind": kind},
    )


# Characters a spreadsheet treats as the start of a formula. Feedback text,
# URLs and user agents are typed by users, so a cell like `=HYPERLINK(...)`
# would run when the owner opens the export in Excel or Sheets (CSV
# injection). A leading apostrophe makes the cell plain text.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_cell(value: str | None) -> str:
    v = value or ""
    return "'" + v if v.startswith(_FORMULA_PREFIXES) else v


@router.get("/admin/feedback.csv")
def export_feedback_csv(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = _feedback_with_context(db, _CSV_EXPORT_MAX_ROWS)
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
            "account_name",
            "user_agent",
        ],
    )
    writer.writeheader()
    for r in rows:
        writer.writerow({
            "id": str(r.id),
            "created_at": r.created_at.isoformat(),
            "kind": _csv_cell(r.kind),
            "text": _csv_cell(r.text),
            "url": _csv_cell(r.url),
            "contact_email": _csv_cell(r.contact_email),
            "account_email": _csv_cell(r.account_email),
            "account_name": _csv_cell(r.account_name),
            "user_agent": _csv_cell(r.user_agent),
        })
    filename = f"clarumen-feedback-{date.today().isoformat()}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── "Would you pay?" beta survey (migration 0209) ─────────────────────────────
# Asked when a free user hits an allowance while prices are hidden. The answer
# is the beta's core signal, so it gets its own table instead of free text.


class PaySurveyIn(BaseModel):
    answer: Literal["yes", "maybe", "no"]
    # Which allowance ran out; same values as quotas.QuotaKind.
    trigger_kind: (
        Literal["jobs", "apps", "coach_sessions", "cv_uploads", "coach_turns"] | None
    ) = None
    price_eur_month: int | None = Field(default=None, ge=0, le=1000)
    comment: str | None = Field(default=None, max_length=1000)
    # Optional: would they want Clarumen to find matching jobs? (migration 0211)
    wants_job_matches: Literal["yes", "maybe", "no"] | None = None


class PaySurveyOut(BaseModel):
    id: UUID
    answer: str
    trigger_kind: str | None
    price_eur_month: int | None
    comment: str | None
    wants_job_matches: str | None
    account_email: str | None
    created_at: datetime


class PaySurveySummary(BaseModel):
    yes: int
    maybe: int
    no: int
    #: Answers to "would you want matched jobs?", keyed yes/maybe/no.
    job_matches: dict[str, int]
    #: Median of the prices given by yes/maybe answers, or None if none given.
    median_price_eur_month: float | None
    responses: list[PaySurveyOut]


@router.post("/feedback/pay-survey", status_code=201)
def submit_pay_survey(
    body: PaySurveyIn,
    account_id: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    from app.models.pay_survey import PaySurveyResponse

    comment = (body.comment or "").strip() or None
    row = PaySurveyResponse(
        account_id=account_id,
        answer=body.answer,
        trigger_kind=body.trigger_kind,
        price_eur_month=body.price_eur_month if body.answer != "no" else None,
        comment=comment,
        wants_job_matches=body.wants_job_matches,
    )
    db.add(row)
    db.commit()
    track(
        "pay_survey_answered",
        account_id=account_id,
        properties={
            "answer": body.answer,
            "trigger_kind": body.trigger_kind,
            "wants_job_matches": body.wants_job_matches,
        },
    )
    return {"id": str(row.id), "ok": True}


@router.get("/admin/pay-survey", response_model=PaySurveySummary)
def list_pay_survey(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PaySurveySummary:
    from statistics import median

    from app.models.pay_survey import PaySurveyResponse

    rows = (
        db.execute(
            select(PaySurveyResponse, Account.email)
            .outerjoin(Account, Account.id == PaySurveyResponse.account_id)
            .order_by(PaySurveyResponse.created_at.desc())
            .limit(1000)
        )
        .all()
    )
    counts = {"yes": 0, "maybe": 0, "no": 0}
    job_matches = {"yes": 0, "maybe": 0, "no": 0}
    prices: list[int] = []
    for r, _email in rows:
        counts[r.answer] = counts.get(r.answer, 0) + 1
        if r.wants_job_matches:
            job_matches[r.wants_job_matches] = job_matches.get(r.wants_job_matches, 0) + 1
        if r.answer != "no" and r.price_eur_month is not None:
            prices.append(r.price_eur_month)
    return PaySurveySummary(
        **counts,
        job_matches=job_matches,
        median_price_eur_month=float(median(prices)) if prices else None,
        responses=[
            PaySurveyOut(
                id=r.id,
                answer=r.answer,
                trigger_kind=r.trigger_kind,
                price_eur_month=r.price_eur_month,
                comment=r.comment,
                wants_job_matches=r.wants_job_matches,
                account_email=email,
                created_at=r.created_at,
            )
            for r, email in rows
        ],
    )
