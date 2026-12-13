"""Accept-side appliers for the coach's capture proposals (coach parity with
MCP, 2026-12-11): a new job, a credential, an outside test result, a note
(on a job or general) and a job outcome.

They live in the api layer, not in `services/proposal_apply.py`, because a
job and an outcome go through the same route functions the app uses
(`api/jobs.create_job`, `api/jobs.update_status`), as the MCP server does:
one door for quota, dedup, the assessment queue, events and signals.
Notes and test results go through `services/capture.py` with
source="coach", so they land exactly where the MCP ones do.

Commit contract: `create_job` and `update_status` commit themselves; the
credential, note and test-result paths do not, and the caller's commit
persists them with the proposal's status.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.jobs import JobCreate, StatusUpdate, create_job, update_status
from app.models.account import Account
from app.models.background import Credential
from app.models.coach_extraction import CoachExtractionProposal
from app.services import capture, url_fetch

_PLACEHOLDER = UUID("00000000-0000-0000-0000-000000000000")

_FETCH_HINT = (
    "Clarumen could not read the ad at that link. Paste the ad text into the chat "
    "and it will be offered again, or add the job from Jobs."
)


def _payload(p: CoachExtractionProposal) -> dict[str, Any]:
    try:
        data = json.loads(p.proposed_value or "")
    except (json.JSONDecodeError, TypeError):
        data = None
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="This suggestion is malformed.")
    return data


def _date(raw: Any) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        return None


def _capture_error(e: capture.CaptureError) -> HTTPException:
    status = 404 if e.code == "job_not_found" else 422
    return HTTPException(status_code=status, detail=e.message)


def apply_job(db: Session, p: CoachExtractionProposal, account: Account) -> UUID:
    if account.subscription_status != "active":  # as account_in_good_standing
        raise HTTPException(status_code=402, detail="Account is not in good standing")
    data = _payload(p)
    url = str(data.get("url") or "")
    text = str(data.get("text") or "")
    if not text:
        if not url:
            raise HTTPException(status_code=422, detail="This suggestion has no job ad.")
        fetched = url_fetch.fetch_job_ad(url)
        if not fetched.ok or len(fetched.text.strip()) < 10:
            raise HTTPException(status_code=422, detail=_FETCH_HINT)
        text = fetched.text
    try:
        body = JobCreate(raw_text=text, source_url=url)
    except ValidationError:
        raise HTTPException(
            status_code=422, detail="The job ad must be between 10 and 50,000 characters."
        ) from None
    try:
        created = create_job(body, aid=account.id, account=account, db=db, source="coach")
    except HTTPException as e:
        if e.status_code == 409 and isinstance(e.detail, dict):
            raise HTTPException(
                status_code=409, detail=str(e.detail.get("message") or "Already in your list.")
            ) from None
        raise
    return created.id


def apply_outcome(db: Session, p: CoachExtractionProposal, aid: UUID) -> None:
    data = _payload(p)
    try:
        body = StatusUpdate(
            status=str(data.get("status") or ""),
            outcome_reason=data.get("outcome_reason"),
            pass_driver=data.get("pass_driver"),
            outcome_note=data.get("note"),
            note="Recorded from a coach session.",
        )
    except ValidationError:
        raise HTTPException(status_code=422, detail="This suggestion is malformed.") from None
    update_status(p.target_id, body, aid=aid, db=db)


def apply_credential(db: Session, p: CoachExtractionProposal, aid: UUID) -> None:
    from app.services.background_import import CredentialIn

    data = _payload(p)
    try:
        body = CredentialIn(
            kind=data.get("kind"),
            name=str(data.get("name") or ""),
            issuer=data.get("issuer"),
            issue_date=_date(data.get("issue_date")),
        )
    except ValidationError:
        raise HTTPException(status_code=422, detail="This suggestion is malformed.") from None
    db.add(Credential(account_id=aid, **body.model_dump()))
    db.flush()


def apply_test_result(db: Session, p: CoachExtractionProposal, aid: UUID) -> None:
    data = _payload(p)
    try:
        capture.add_test_result(
            db,
            aid,
            test_name=str(data.get("test_name") or ""),
            summary=str(data.get("summary") or ""),
            provider=data.get("provider"),
            taken_on=_date(data.get("taken_on")),
            scores=data.get("scores"),
            source="coach",
        )
    except capture.CaptureError as e:
        raise _capture_error(e) from None


def apply_note(db: Session, p: CoachExtractionProposal, aid: UUID) -> None:
    data = _payload(p)
    job_id = None if p.target_id == _PLACEHOLDER else p.target_id
    try:
        capture.save_note(db, aid, text=str(data.get("text") or ""), job_id=job_id, source="coach")
    except capture.CaptureError as e:
        raise _capture_error(e) from None
