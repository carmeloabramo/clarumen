"""The capture layer: one way in for what a user tells Clarumen outside its
forms (MCP plan, Phase 1a).

Both doors use it: the app's own Notes and "Other test results" screens, the
MCP tools `save_note` and `add_test_result`, and later the coach's proposal
cards. Every save:

1. writes a durable row (`user_notes` or `external_test_results`) the user
   can see, edit and delete;
2. stages a short profile signal so the nightly pass learns from it (signals
   are clipped to 600 characters and swept after 90 days; the row is what
   lasts);
3. runs the injection filter over the text (flag, never block), because these
   rows reach agent context;
4. answers with where it landed, so the client can tell the user.

Nothing here commits; the caller does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.capture import ExternalTestResult, UserNote
from app.models.job import Job
from app.services import injection_filter, profile_signals

NOTE_MAX_CHARS = 8_000
SUMMARY_MAX_CHARS = 4_000
TEST_NAME_MAX = 120
PROVIDER_MAX = 120
MAX_SCORES = 50
SCORE_TEXT_MAX = 60
#: Upper bounds per account, so a runaway agent cannot fill the tables.
MAX_NOTES = 2_000
MAX_TEST_RESULTS = 200

SOURCES = frozenset({"app", "mcp", "coach"})

_SPACES = re.compile(r"[ \t]+")


class CaptureError(ValueError):
    """Bad input, or a limit reached. The message is safe to show the user."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Landed:
    id: UUID
    kind: str  # "note" | "job_note" | "test_result"
    where: str

    def as_dict(self) -> dict[str, Any]:
        return {"id": str(self.id), "saved_as": self.kind, "where_it_landed": self.where}


def _tidy(text: str | None) -> str:
    lines = [_SPACES.sub(" ", ln).strip() for ln in (text or "").replace("\r\n", "\n").split("\n")]
    out = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", out)


def _source(source: str) -> str:
    if source not in SOURCES:
        raise ValueError(f"unknown capture source {source!r}")
    return source


def _client(name: str | None) -> str | None:
    n = (name or "").strip()
    return n[:80] or None


def _flag(db: Session, aid: UUID, endpoint: str, text: str) -> None:
    matched = injection_filter.scan(text)
    if matched:
        injection_filter.flag(db, aid, endpoint, "text", text, matched)


def _own_job(db: Session, aid: UUID, job_id: UUID) -> Job:
    job = db.execute(
        select(Job).where(Job.id == job_id, Job.account_id == aid)
    ).scalar_one_or_none()
    if job is None:
        raise CaptureError("job_not_found", "No job with that id in this account.")
    return job


# ── Notes ─────────────────────────────────────────────────────────────────────


def note_body(text: str | None) -> str:
    body = _tidy(text)
    if not body:
        raise CaptureError("empty", "The note is empty.")
    if len(body) > NOTE_MAX_CHARS:
        raise CaptureError("too_long", f"Notes can be up to {NOTE_MAX_CHARS:,} characters.")
    return body


def save_note(
    db: Session,
    aid: UUID,
    *,
    text: str,
    job_id: UUID | None = None,
    source: str,
    client_name: str | None = None,
) -> tuple[UserNote, Landed]:
    body = note_body(text)
    job = _own_job(db, aid, job_id) if job_id else None
    count = db.execute(
        select(func.count()).select_from(UserNote).where(UserNote.account_id == aid)
    ).scalar_one()
    if count >= MAX_NOTES:
        raise CaptureError(
            "limit", f"You have {MAX_NOTES:,} notes. Delete some before adding more."
        )
    note = UserNote(
        account_id=aid,
        job_id=job.id if job else None,
        body=body,
        source=_source(source),
        client_name=_client(client_name),
    )
    db.add(note)
    db.flush()
    _flag(db, aid, f"capture.note[{source}]", body)
    payload: dict[str, Any] = {"text": profile_signals.clip(body), "origin": source}
    if client_name:
        payload["client"] = _client(client_name)
    if job is not None:
        payload.update(title=job.title, company=job.company)
        profile_signals.record(
            db, aid, source="capture", kind="job_note_saved", payload=payload, source_id=note.id
        )
        label = " at ".join(x for x in (job.title, job.company) if x) or "the job"
        where = f"Clarumen, on the timeline of {label} (Jobs, open the job)."
        return note, Landed(note.id, "job_note", where)
    profile_signals.record(
        db, aid, source="capture", kind="note_saved", payload=payload, source_id=note.id
    )
    where = "Clarumen, Your profile, Notes. The nightly profile pass will learn from it."
    return note, Landed(note.id, "note", where)


def edit_note(db: Session, aid: UUID, note_id: UUID, *, text: str) -> UserNote:
    note = get_note(db, aid, note_id)
    note.body = note_body(text)
    _flag(db, aid, "capture.note_edit", note.body)
    return note


def get_note(db: Session, aid: UUID, note_id: UUID) -> UserNote:
    note = db.execute(
        select(UserNote).where(UserNote.id == note_id, UserNote.account_id == aid)
    ).scalar_one_or_none()
    if note is None:
        raise CaptureError("not_found", "Note not found.")
    return note


def list_notes(
    db: Session, aid: UUID, *, job_id: UUID | None = None, general_only: bool = False,
    limit: int = 200,
) -> list[UserNote]:
    stmt = select(UserNote).where(UserNote.account_id == aid)
    if job_id is not None:
        stmt = stmt.where(UserNote.job_id == job_id)
    elif general_only:
        stmt = stmt.where(UserNote.job_id.is_(None))
    return list(
        db.execute(stmt.order_by(UserNote.created_at.desc()).limit(limit)).scalars()
    )


# ── External test results ─────────────────────────────────────────────────────


def _scores(raw: Any) -> dict[str, Any] | None:
    if raw in (None, {}, []):
        return None
    if not isinstance(raw, dict):
        raise CaptureError("bad_scores", "Scores must be a list of names and values.")
    if len(raw) > MAX_SCORES:
        raise CaptureError("bad_scores", f"Up to {MAX_SCORES} scores per result.")
    out: dict[str, Any] = {}
    for k, v in raw.items():
        key = _tidy(str(k))[:SCORE_TEXT_MAX]
        if not key:
            continue
        if isinstance(v, bool) or v is None:
            raise CaptureError("bad_scores", "Each score needs a number or a short text.")
        if isinstance(v, int | float):
            out[key] = v
        else:
            out[key] = _tidy(str(v))[:SCORE_TEXT_MAX]
    return out or None


def add_test_result(
    db: Session,
    aid: UUID,
    *,
    test_name: str,
    summary: str,
    provider: str | None = None,
    taken_on: date | None = None,
    scores: Any = None,
    source: str,
    client_name: str | None = None,
) -> tuple[ExternalTestResult, Landed]:
    name = _tidy(test_name).replace("\n", " ")[:TEST_NAME_MAX]
    if not name:
        raise CaptureError("empty", "Give the test a name.")
    text = _tidy(summary)
    if not text:
        raise CaptureError("empty", "Add the result or what the report says.")
    if len(text) > SUMMARY_MAX_CHARS:
        raise CaptureError(
            "too_long", f"The result can be up to {SUMMARY_MAX_CHARS:,} characters."
        )
    if taken_on is not None and taken_on > date.today():
        raise CaptureError("bad_date", "The test date is in the future.")
    count = db.execute(
        select(func.count())
        .select_from(ExternalTestResult)
        .where(ExternalTestResult.account_id == aid)
    ).scalar_one()
    if count >= MAX_TEST_RESULTS:
        raise CaptureError("limit", f"You have {MAX_TEST_RESULTS} test results. Delete one first.")
    row = ExternalTestResult(
        account_id=aid,
        test_name=name,
        provider=(_tidy(provider).replace("\n", " ")[:PROVIDER_MAX] or None),
        taken_on=taken_on,
        summary=text,
        scores=_scores(scores),
        source=_source(source),
        client_name=_client(client_name),
    )
    db.add(row)
    db.flush()
    _flag(db, aid, f"capture.test_result[{source}]", f"{name}\n{text}")
    payload: dict[str, Any] = {
        "test": name,
        "provider": row.provider,
        "taken_on": taken_on.isoformat() if taken_on else None,
        "text": profile_signals.clip(text),
        "origin": source,
    }
    if row.scores:
        payload["scores"] = dict(list(row.scores.items())[:15])
    profile_signals.record(
        db, aid, source="capture", kind="test_result_added", payload=payload, source_id=row.id
    )
    where = "Clarumen, Personality tests, Other test results."
    return row, Landed(row.id, "test_result", where)


def get_test_result(db: Session, aid: UUID, result_id: UUID) -> ExternalTestResult:
    row = db.execute(
        select(ExternalTestResult).where(
            ExternalTestResult.id == result_id, ExternalTestResult.account_id == aid
        )
    ).scalar_one_or_none()
    if row is None:
        raise CaptureError("not_found", "Test result not found.")
    return row


def list_test_results(db: Session, aid: UUID) -> list[ExternalTestResult]:
    return list(
        db.execute(
            select(ExternalTestResult)
            .where(ExternalTestResult.account_id == aid)
            .order_by(ExternalTestResult.created_at.desc())
        ).scalars()
    )
