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


# ── Preferences, achievements, credentials (MCP plan PR 14) ───────────────────
#
# These land in the tables the app already shows. A preference from an outside
# app is only a SUGGESTION: it reaches no prompt until the user confirms it on
# Your profile (profile_preferences.confirmed is the only path into an LLM).
# Achievements and credentials land directly, like a note: the user sees,
# edits and deletes them in the app.

PREFERENCE_REASON_MAX = 300
MAX_PENDING_SUGGESTIONS = 20
#: A dismissed suggestion is not offered again for this long (the nightly
#: sweep deletes dismissed rows after 90 days).
SUGGESTION_MEMORY_DAYS = 90
MAX_ACHIEVEMENTS = 500
MAX_CREDENTIALS = 200


def _line(text: str | None, limit: int) -> str:
    return " ".join((text or "").split())[:limit]


def suggest_preference(
    db: Session,
    aid: UUID,
    *,
    text: str,
    rationale: str | None = None,
    source: str,
    client_name: str | None = None,
) -> tuple[Any, Landed]:
    from app.models.profile_preference import ProfilePreference
    from app.services import profile_preferences as prefs

    if _source(source) == "app":
        raise ValueError("a preference typed in the app is confirmed, not suggested")
    body = " ".join((text or "").split())
    if not body:
        raise CaptureError("empty", "The preference is empty.")
    if len(body) > prefs.MAX_TEXT_CHARS:
        raise CaptureError(
            "too_long", f"Keep a preference under {prefs.MAX_TEXT_CHARS} characters."
        )
    folded = body.casefold()
    rows = db.execute(
        select(ProfilePreference).where(ProfilePreference.account_id == aid)
    ).scalars().all()
    for row in rows:
        if " ".join(row.text.split()).casefold() == folded:
            where = {
                "confirmed": "Already in Clarumen, Your profile, Preferences (confirmed).",
                "suggested": (
                    "Already waiting for the user on Clarumen, Your profile, Preferences."
                ),
                "dismissed": "The user dismissed this suggestion before; it was not added again.",
            }[row.status]
            return row, Landed(row.id, "preference_existing", where)
    pending = sum(1 for r in rows if r.status == "suggested")
    if pending >= MAX_PENDING_SUGGESTIONS:
        raise CaptureError(
            "limit",
            f"{MAX_PENDING_SUGGESTIONS} suggestions are already waiting for the user. "
            "Ask them to review those on Your profile first.",
        )
    reason = _line(rationale, PREFERENCE_REASON_MAX) or None
    client = _client(client_name)
    row = ProfilePreference(
        account_id=aid,
        text=body,
        status="suggested",
        origin=source,
        evidence=[{"source": source, "client": client}] if client else [{"source": source}],
        rationale=reason,
    )
    db.add(row)
    db.flush()
    _flag(db, aid, f"capture.preference[{source}]", f"{body}\n{reason or ''}")
    where = (
        "Clarumen, Your profile, Preferences, as a suggestion. It takes effect only "
        "once the user confirms it there."
    )
    return row, Landed(row.id, "preference_suggestion", where)


def add_achievement(
    db: Session,
    aid: UUID,
    *,
    title: str,
    context: str | None = None,
    metric: str | None = None,
    skills: list[str] | None = None,
    role_id: UUID | None = None,
    source: str,
) -> tuple[Any, Landed]:
    from app.models.achievement import Achievement
    from app.models.career_role import CareerRole

    _source(source)
    name = _line(title, 300)
    if not name:
        raise CaptureError("empty", "Give the achievement a title.")
    ctx = _tidy(context)[:2000] or None
    met = _line(metric, 600) or None
    tags = [t for t in (_line(s, 60) for s in (skills or [])) if t][:12]
    role = None
    if role_id is not None:
        role = db.get(CareerRole, role_id)
        if role is None or role.account_id != aid:
            raise CaptureError("role_not_found", "No role with that id in this account.")
    existing = db.execute(
        select(Achievement).where(Achievement.account_id == aid)
    ).scalars().all()
    for a in existing:
        if " ".join(a.title.split()).casefold() == name.casefold():
            return a, Landed(
                a.id,
                "achievement_existing",
                "Already in Clarumen, Strategy, Achievements. Nothing new was added.",
            )
    if len(existing) >= MAX_ACHIEVEMENTS:
        raise CaptureError(
            "limit", f"You have {MAX_ACHIEVEMENTS} achievements. Delete some before adding more."
        )
    row = Achievement(
        account_id=aid,
        role_id=role.id if role else None,
        title=name,
        context=ctx,
        metric=met,
        skills=tags,
    )
    db.add(row)
    db.flush()
    _flag(db, aid, f"capture.achievement[{source}]", "\n".join(x for x in (name, ctx, met) if x))
    label = f" under {role.title} at {role.company}" if role else ""
    where = f"Clarumen, Strategy, Achievements{label}. CVs and assessments use it from now on."
    return row, Landed(row.id, "achievement", where)


def add_credential(
    db: Session,
    aid: UUID,
    *,
    kind: str,
    name: str,
    issuer: str | None = None,
    issue_date: date | None = None,
    source: str,
) -> tuple[Any, Landed]:
    from app.models.background import Credential

    _source(source)
    if kind not in ("certification", "course"):
        raise CaptureError("bad_kind", "kind must be certification or course.")
    title = _line(name, 200)
    if not title:
        raise CaptureError("empty", "Give the credential a name.")
    if issue_date is not None and issue_date > date.today():
        raise CaptureError("bad_date", "The issue date is in the future.")
    existing = db.execute(select(Credential).where(Credential.account_id == aid)).scalars().all()
    for c in existing:
        if c.name.casefold() == title.casefold():
            return c, Landed(
                c.id,
                "credential_existing",
                "Already in Clarumen, Career Base, Background. Nothing new was added.",
            )
    if len(existing) >= MAX_CREDENTIALS:
        raise CaptureError("limit", f"You have {MAX_CREDENTIALS} credentials. Delete one first.")
    row = Credential(
        account_id=aid,
        kind=kind,
        name=title,
        issuer=_line(issuer, 200) or None,
        issue_date=issue_date,
    )
    db.add(row)
    db.flush()
    _flag(db, aid, f"capture.credential[{source}]", f"{title}\n{row.issuer or ''}")
    where = "Clarumen, Career Base, Background, Certifications & Courses."
    return row, Landed(row.id, kind, where)
