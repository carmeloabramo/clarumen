"""Mock-interview API — Bucket A A18 (text-only MVP).

Three endpoints:

- ``POST /jobs/{job_id}/mock-interview/start`` — create a session, generate
  3 STAR questions, return the first question.
- ``POST /mock-interview/{session_id}/answer`` — submit an answer for the
  current question, get per-answer feedback, advance to the next question
  (or complete the session if this was the third).
- ``GET /mock-interview/{session_id}`` — full session for the review pane.

Quota gating: free tier gets 1 per account lifetime as a wow-trigger
(mirrors the free coach-session decision). Pro tiers are unlimited.
Free-tier check + increment happen in the start endpoint so a half-
finished session still counts (otherwise free users could abandon at
turn 1 and burn the LLM quota repeatedly).

Quota counter: ``accounts.lifetime_mock_interviews`` (migration 0097).
For free accounts the increment is one conditional UPDATE (A4), so
concurrent starts can't both pass the cap.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents import LLM_USER_FACING_ERROR, LLMError
from app.agents.interview_mock import (
    _QUESTIONS_PER_SESSION,
    generate_feedback,
    generate_questions,
)
from app.api.deps import account_in_good_standing, current_account
from app.db import get_db
from app.models.account import Account
from app.models.job import Job
from app.models.mock_interview import MockInterviewSession, MockInterviewTurn
from app.models.strategy import MasterCV
from app.services import profile_signals, rate_limit
from app.services.quotas import is_free

log = logging.getLogger(__name__)

router = APIRouter(tags=["mock-interview"])

_FREE_LIFETIME_LIMIT = 1


def _resolve_candidate_summary(db: Session, account_id: UUID) -> str:
    """Return a one-paragraph candidate context to feed the question
    generator. Preference order: LinkedIn-primary master CV → first non-
    empty master CV → empty string (the agent handles bare-context).
    Cap at 2000 chars so the prompt stays Sonnet-friendly.
    """
    cvs = (
        db.execute(
            select(MasterCV)
            .where(MasterCV.account_id == account_id)
            .order_by(MasterCV.is_linkedin_primary.desc(), MasterCV.composed_at.desc())
        )
        .scalars()
        .all()
    )
    for cv in cvs:
        body = (cv.content_md or "").strip()
        if body:
            return body[:2000]
    return ""


# ── Schemas ──────────────────────────────────────────────────────────


class StartResponse(BaseModel):
    session_id: UUID
    total: int
    current_idx: int
    question: str
    status: str


class AnswerBody(BaseModel):
    answer: str = Field(min_length=1, max_length=8000)


class AnswerResponse(BaseModel):
    feedback: dict
    score: int | None
    completed: bool
    next_question: str | None
    current_idx: int


class TurnOut(BaseModel):
    idx: int
    question: str
    answer: str | None
    feedback: dict | None
    score: int | None


class SessionOut(BaseModel):
    id: UUID
    job_id: UUID | None
    status: str
    current_question_idx: int
    total: int
    created_at: datetime
    completed_at: datetime | None
    turns: list[TurnOut]


# ── Endpoints ───────────────────────────────────────────────────────


@router.post("/jobs/{job_id}/mock-interview/start", response_model=StartResponse)
def start_mock_interview(
    job_id: UUID,
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> StartResponse:
    """Create a mock-interview session for a specific job + generate the
    3 STAR questions in a single LLM call. Returns the first question;
    the next two are persisted in `mock_interview_turns` and revealed via
    the answer endpoint.

    Quota: free tier 1/lifetime. Pro tiers unlimited. Counter increments
    BEFORE the LLM call so abandoned sessions still count (otherwise free
    users could spam the questions endpoint).
    """
    # Quota gate — first, before any LLM cost. The cheap read gives a fast
    # 402; the atomic UPDATE below is what actually enforces the cap.
    if is_free(account) and account.lifetime_mock_interviews >= _FREE_LIFETIME_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Upgrade required",
        )
    rate_limit.check(account.id)
    rate_limit.check_keyed("heavy_llm", str(account.id), max_calls=30, window_seconds=3600)

    job = db.get(Job, job_id)
    if not job or job.account_id != account.id:
        raise HTTPException(status_code=404, detail="Job not found")

    jd_text = (job.raw_text or "").strip()
    if not jd_text:
        raise HTTPException(
            status_code=400,
            detail="Job has no description text to base interview questions on",
        )

    candidate_summary = _resolve_candidate_summary(db, account.id)

    # Increment counter BEFORE the LLM call. The increment is INSIDE the
    # request transaction — there is no commit() between here and the
    # final db.commit() at the bottom of this function. Any HTTPException
    # raised below (including the 502 in the LLMError branch) propagates
    # out of get_db, which rolls the entire transaction back, discarding
    # this increment automatically.
    #
    # INVARIANT: do not add a db.commit() between this line and the LLM
    # call below. The transactional rollback IS the quota refund on
    # LLM failure. A premature commit would break that guarantee and the
    # except branch would need to re-do the work the transaction was
    # going to do for free.
    #
    # A4: for a free account the increment is a single conditional UPDATE, so
    # two requests sent at once can't both read "0 used" and both start a
    # session — the second matches no row and gets the 402.
    cap = update(Account).where(Account.id == account.id)
    if is_free(account):
        cap = cap.where(Account.lifetime_mock_interviews < _FREE_LIFETIME_LIMIT)
    claimed = db.execute(
        cap.values(lifetime_mock_interviews=Account.lifetime_mock_interviews + 1)
        .returning(Account.id)
    ).scalar_one_or_none()
    if claimed is None:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Upgrade required",
        )

    try:
        questions = generate_questions(db, account.id, jd_text, candidate_summary)
    except LLMError as exc:
        # No manual rollback needed — see INVARIANT above. The 502
        # raise unwinds through get_db, which calls session.rollback().
        log.warning("mock interview LLM call failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from exc

    session_row = MockInterviewSession(
        account_id=account.id,
        job_id=job.id,
        status="open",
        current_question_idx=0,
        language=account.interface_language,
    )
    db.add(session_row)
    db.flush()

    for idx, q in enumerate(questions):
        db.add(
            MockInterviewTurn(
                session_id=session_row.id,
                idx=idx,
                question=q,
            )
        )
    db.commit()
    db.refresh(session_row)

    return StartResponse(
        session_id=session_row.id,
        total=len(questions),
        current_idx=0,
        question=questions[0],
        status=session_row.status,
    )


def _record_completed_signal(
    db: Session, account_id: UUID, session_row: MockInterviewSession, job: Job
) -> None:
    """Cross-tab learning: per-question score and gap lines, so the nightly
    pass can see gaps that keep coming back across interviews. Staged before
    the caller's commit; the just-answered turn is already on the session."""
    turns = (
        db.execute(
            select(MockInterviewTurn)
            .where(MockInterviewTurn.session_id == session_row.id)
            .order_by(MockInterviewTurn.idx)
        )
        .scalars()
        .all()
    )
    profile_signals.record(
        db,
        account_id,
        source="mock_interview",
        source_id=session_row.id,
        kind="mock_interview_completed",
        payload={
            "job_id": str(job.id),
            "title": profile_signals.clip(job.title, 200),
            "company": profile_signals.clip(job.company, 200),
            "questions": [
                {
                    "question": profile_signals.clip(t.question, 300),
                    "score": t.score,
                    "gaps": [
                        profile_signals.clip(str(g), 300)
                        for g in ((t.feedback_json or {}).get("gaps") or [])[:4]
                    ],
                }
                for t in turns
            ],
        },
    )


@router.post("/mock-interview/{session_id}/answer", response_model=AnswerResponse)
def submit_answer(
    session_id: UUID,
    body: AnswerBody,
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> AnswerResponse:
    """Persist the user's answer for the current question, generate
    per-answer feedback, advance to the next question (or complete the
    session if this was the last).
    """
    session_row = db.get(MockInterviewSession, session_id)
    if not session_row or session_row.account_id != account.id:
        raise HTTPException(status_code=404, detail="Session not found")
    if session_row.status != "open":
        raise HTTPException(
            status_code=400, detail=f"Session is {session_row.status}, not open"
        )

    current_idx = session_row.current_question_idx
    turn = (
        db.execute(
            select(MockInterviewTurn).where(
                MockInterviewTurn.session_id == session_row.id,
                MockInterviewTurn.idx == current_idx,
            )
        )
        .scalar_one_or_none()
    )
    if turn is None:
        raise HTTPException(status_code=500, detail="Session has no current turn")
    if turn.answer is not None:
        raise HTTPException(
            status_code=400, detail="Answer already submitted for the current question"
        )

    # Resolve the JD again — answers don't carry it; the session stores
    # the link to the job, the job carries the JD body.
    if session_row.job_id is None:
        raise HTTPException(
            status_code=500, detail="Session has no associated job; cannot generate feedback"
        )
    job = db.get(Job, session_row.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Associated job no longer exists")

    rate_limit.check(account.id)
    try:
        feedback = generate_feedback(
            db, account.id, (job.raw_text or "").strip(), turn.question, body.answer
        )
    except LLMError as exc:
        log.warning("mock interview LLM call failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from exc

    turn.answer = body.answer
    turn.feedback_json = feedback
    turn.score = feedback.get("score")

    next_idx = current_idx + 1
    completed = next_idx >= _QUESTIONS_PER_SESSION
    session_row.current_question_idx = next_idx
    if completed:
        session_row.status = "completed"
        session_row.completed_at = datetime.now(UTC)
        _record_completed_signal(db, account.id, session_row, job)

    db.commit()

    next_question: str | None = None
    if not completed:
        next_turn = (
            db.execute(
                select(MockInterviewTurn).where(
                    MockInterviewTurn.session_id == session_row.id,
                    MockInterviewTurn.idx == next_idx,
                )
            )
            .scalar_one_or_none()
        )
        if next_turn is not None:
            next_question = next_turn.question

    return AnswerResponse(
        feedback=feedback,
        score=feedback.get("score"),
        completed=completed,
        next_question=next_question,
        current_idx=next_idx,
    )


@router.get("/mock-interview/{session_id}", response_model=SessionOut)
def get_session(
    session_id: UUID,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> SessionOut:
    """Full session for the review pane. Includes every turn — answered
    or not — so the frontend can render the progression.
    """
    session_row = db.get(MockInterviewSession, session_id)
    if not session_row or session_row.account_id != account.id:
        raise HTTPException(status_code=404, detail="Session not found")

    turns = (
        db.execute(
            select(MockInterviewTurn)
            .where(MockInterviewTurn.session_id == session_row.id)
            .order_by(MockInterviewTurn.idx.asc())
        )
        .scalars()
        .all()
    )

    return SessionOut(
        id=session_row.id,
        job_id=session_row.job_id,
        status=session_row.status,
        current_question_idx=session_row.current_question_idx,
        total=len(turns),
        created_at=session_row.created_at,
        completed_at=session_row.completed_at,
        turns=[
            TurnOut(
                idx=t.idx,
                question=t.question,
                answer=t.answer,
                feedback=t.feedback_json,
                score=t.score,
            )
            for t in turns
        ],
    )
