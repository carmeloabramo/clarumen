"""Notes and other test results: the app's door into the capture layer.

`/notes` lists, adds, edits and deletes the user's notes (general ones on
Your profile, job ones on the job page). `/test-results` does the same for
results of tests taken outside Clarumen (Personality tests, "Other test
results"). The MCP tools write through the same service
(services/capture.py), with `source="mcp"`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import current_account_id
from app.db import get_db
from app.models.capture import ExternalTestResult, UserNote
from app.services import capture

router = APIRouter(tags=["capture"])


def _raise(e: capture.CaptureError) -> None:
    status = 404 if e.code in ("not_found", "job_not_found") else 422
    raise HTTPException(status_code=status, detail={"code": e.code, "message": e.message})


# ── Notes ─────────────────────────────────────────────────────────────────────


class NoteOut(BaseModel):
    id: UUID
    job_id: UUID | None
    body: str
    source: str
    client_name: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, n: UserNote) -> NoteOut:
        return cls(
            id=n.id, job_id=n.job_id, body=n.body, source=n.source,
            client_name=n.client_name, created_at=n.created_at, updated_at=n.updated_at,
        )


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=capture.NOTE_MAX_CHARS + 500)
    job_id: UUID | None = None


class NotePatch(BaseModel):
    body: str = Field(min_length=1, max_length=capture.NOTE_MAX_CHARS + 500)


@router.get("/notes", response_model=list[NoteOut])
def list_notes(
    job_id: UUID | None = None,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> list[NoteOut]:
    """General notes (no `job_id`), or the notes on one job."""
    rows = capture.list_notes(db, aid, job_id=job_id, general_only=job_id is None)
    return [NoteOut.from_model(n) for n in rows]


@router.post("/notes", response_model=NoteOut)
def add_note(
    body: NoteIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> NoteOut:
    try:
        note, _ = capture.save_note(db, aid, text=body.body, job_id=body.job_id, source="app")
    except capture.CaptureError as e:
        _raise(e)
    db.commit()
    db.refresh(note)
    return NoteOut.from_model(note)


@router.patch("/notes/{note_id}", response_model=NoteOut)
def edit_note(
    note_id: UUID,
    body: NotePatch,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> NoteOut:
    try:
        note = capture.edit_note(db, aid, note_id, text=body.body)
    except capture.CaptureError as e:
        _raise(e)
    db.commit()
    db.refresh(note)
    return NoteOut.from_model(note)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(
    note_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    try:
        note = capture.get_note(db, aid, note_id)
    except capture.CaptureError as e:
        _raise(e)
    db.delete(note)
    db.commit()
    return Response(status_code=204)


# ── Other test results ────────────────────────────────────────────────────────


class OtherResultOut(BaseModel):
    id: UUID
    test_name: str
    provider: str | None
    taken_on: date | None
    summary: str
    scores: dict[str, Any] | None
    source: str
    client_name: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, r: ExternalTestResult) -> OtherResultOut:
        return cls(
            id=r.id, test_name=r.test_name, provider=r.provider, taken_on=r.taken_on,
            summary=r.summary, scores=r.scores, source=r.source, client_name=r.client_name,
            created_at=r.created_at,
        )


class OtherResultIn(BaseModel):
    test_name: str = Field(min_length=1, max_length=capture.TEST_NAME_MAX)
    summary: str = Field(min_length=1, max_length=capture.SUMMARY_MAX_CHARS + 200)
    provider: str | None = Field(default=None, max_length=capture.PROVIDER_MAX)
    taken_on: date | None = None


@router.get("/test-results", response_model=list[OtherResultOut])
def list_test_results(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> list[OtherResultOut]:
    return [OtherResultOut.from_model(r) for r in capture.list_test_results(db, aid)]


@router.post("/test-results", response_model=OtherResultOut)
def add_test_result(
    body: OtherResultIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> OtherResultOut:
    try:
        row, _ = capture.add_test_result(
            db, aid, test_name=body.test_name, summary=body.summary,
            provider=body.provider, taken_on=body.taken_on, source="app",
        )
    except capture.CaptureError as e:
        _raise(e)
    db.commit()
    db.refresh(row)
    return OtherResultOut.from_model(row)


@router.delete("/test-results/{result_id}", status_code=204)
def delete_test_result(
    result_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    try:
        row = capture.get_test_result(db, aid, result_id)
    except capture.CaptureError as e:
        _raise(e)
    db.delete(row)
    db.commit()
    return Response(status_code=204)
