from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents import BudgetExceeded, LLMError
from app.agents import coach as coach_agent
from app.agents import topic_classifier
from app.agents.coach_extractor import extract_role_proposals
from app.api.deps import current_account_id, require_active_subscription
from app.db import get_db
from app.models.career_role import CareerRole
from app.models.coach_extraction import CoachExtractionProposal
from app.models.coach_session import CoachSession
from app.services.agent_refusals import log_refusal
from app.services.coach_config import get_coach_config
from app.services.career_render import sync_career_base_doc

router = APIRouter(prefix="/coach", tags=["coach"])


_ALLOWED_CONTEXTS = {"coach", "career_base"}


class CoachSessionOut(BaseModel):
    id: UUID
    phase: str
    focus_notes: str
    messages: list
    synthesis: dict | None
    status: str
    context: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StartSessionIn(BaseModel):
    focus_notes: str = ""
    context: str = "coach"


class MessageIn(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


def _get_open_session(db: Session, session_id: UUID, account_id: UUID) -> CoachSession:
    session = db.get(CoachSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.account_id != account_id:
        raise HTTPException(status_code=403, detail="Forbidden")
    return session


@router.get("/sessions/current", response_model=CoachSessionOut)
def get_current_session(
    aid: UUID = Depends(current_account_id),
    context: str = "coach",
    db: Session = Depends(get_db),
) -> CoachSession:
    if context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {context}")
    row = db.execute(
        select(CoachSession)
        .where(
            CoachSession.account_id == aid,
            CoachSession.status == "open",
            CoachSession.context == context,
        )
        .order_by(CoachSession.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="No open session")
    return row


@router.post("/sessions", response_model=CoachSessionOut)
def create_session(
    body: StartSessionIn,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    if body.context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {body.context}")
    session = CoachSession(
        id=uuid4(),
        account_id=aid,
        focus_notes=body.focus_notes,
        messages=[],
        phase="chat",
        status="open",
        context=body.context,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.post("/sessions/{session_id}/message", response_model=CoachSessionOut)
def send_message(
    session_id: UUID,
    body: MessageIn,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    session = _get_open_session(db, session_id, aid)

    cfg = get_coach_config(db)

    # Layer 4: per-session turn cap (each turn = user + assistant message)
    if len(session.messages) >= cfg.max_turns_per_session * 2:
        log_refusal(db, aid, "coach", body.content, "session_cap")
        raise HTTPException(
            status_code=429,
            detail={
                "code": "session_cap",
                "message": (
                    f"This session has reached {cfg.max_turns_per_session} turns. "
                    "Start a new session to continue."
                ),
            },
        )

    # Layer 2: topic classifier — block off-topic messages before invoking Opus
    verdict = topic_classifier.classify(body.content)
    if not verdict.get("on_topic", True):
        log_refusal(db, aid, "coach", body.content, "off_topic", verdict)
        raise HTTPException(
            status_code=422,
            detail={
                "code": "off_topic",
                "reason": verdict.get("reason", "outside career scope"),
                "message": (
                    "I can only help with career, work, and professional development topics. "
                    "Try asking about your CV, a job, your direction, or interview prep."
                ),
            },
        )

    msgs = list(session.messages)
    msgs.append({"role": "user", "content": body.content})
    try:
        reply = coach_agent.coach_turn(db, aid, msgs, context=session.context)
    except BudgetExceeded as e:
        log_refusal(db, aid, "coach", body.content, "budget_exceeded")
        raise HTTPException(
            status_code=429,
            detail={"code": "budget_exceeded", "scope": e.scope, "message": str(e)},
        )
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    msgs.append({"role": "assistant", "content": reply})
    session.messages = msgs
    session.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(session)

    from app.services.analytics import track
    track(
        "coach_message_sent",
        account_id=aid,
        properties={"turn_count_after": len(session.messages) // 2},
    )

    return session


@router.post("/sessions/{session_id}/synthesize", response_model=CoachSessionOut)
def synthesize_session(
    session_id: UUID,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    session = _get_open_session(db, session_id, aid)
    msgs = list(session.messages)
    try:
        result = coach_agent.coach_synthesize(db, aid, msgs)
    except BudgetExceeded as e:
        log_refusal(db, aid, "coach", "<synthesize>", "budget_exceeded")
        raise HTTPException(
            status_code=429,
            detail={"code": "budget_exceeded", "scope": e.scope, "message": str(e)},
        )
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if isinstance(result, dict) and result.get("error") == "insufficient_depth":
        raise HTTPException(
            status_code=400,
            detail={
                "code": "insufficient_depth",
                "message": "Not enough of your own words yet for a grounded synthesis. Keep chatting — the coach will pull a synthesis together once you've shared a concrete energiser, drain, and constraint.",
            },
        )
    session.synthesis = result
    session.phase = "synthesis"
    session.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(session)
    return session


@router.post("/sessions/{session_id}/close")
def close_session(
    session_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    session = _get_open_session(db, session_id, aid)
    session.status = "closed"
    session.updated_at = datetime.utcnow()
    db.commit()
    return {"ok": True}


# ──────────────────────────────────────────────────────────────────────────
# Coach-driven enrichment proposals (Phase 1: roles only)
# ──────────────────────────────────────────────────────────────────────────


class ProposalOut(BaseModel):
    id: UUID
    target_table: str
    target_id: UUID
    field: str
    intent: str
    target_index: int | None
    proposed_value: str | None
    previous_value: str | None
    source_message_index: int | None
    rationale: str | None
    status: str
    soft_suggestion: bool
    coach_session_id: UUID
    # Display context — populated server-side so the review UI doesn't need
    # a second fetch per proposal.
    role_title: str | None = None
    role_company: str | None = None

    model_config = {"from_attributes": True}


def _proposal_to_out(p: CoachExtractionProposal, role: CareerRole | None) -> ProposalOut:
    return ProposalOut(
        id=p.id,
        target_table=p.target_table,
        target_id=p.target_id,
        field=p.field,
        intent=p.intent,
        target_index=p.target_index,
        proposed_value=p.proposed_value,
        previous_value=p.previous_value,
        source_message_index=p.source_message_index,
        rationale=p.rationale,
        status=p.status,
        soft_suggestion=p.soft_suggestion,
        coach_session_id=p.coach_session_id,
        role_title=role.title if role else None,
        role_company=role.company if role else None,
    )


def _hydrate(db: Session, proposals: list[CoachExtractionProposal]) -> list[ProposalOut]:
    role_ids = {p.target_id for p in proposals if p.target_table == "career_roles"}
    roles_by_id: dict[UUID, CareerRole] = {}
    if role_ids:
        rows = db.execute(
            select(CareerRole).where(CareerRole.id.in_(role_ids))
        ).scalars().all()
        roles_by_id = {r.id: r for r in rows}
    return [_proposal_to_out(p, roles_by_id.get(p.target_id)) for p in proposals]


@router.post("/sessions/{session_id}/extract", response_model=list[ProposalOut])
def extract_proposals(
    session_id: UUID,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> list[ProposalOut]:
    """Run the extractor against a coach session. Replaces any pending
    proposals from prior runs of this session with the latest extraction
    so re-triggering on the same conversation produces fresh state without
    duplicates. Returns [] silently if the conversation is too short, the
    extractor fails, or no proposals are produced."""
    session = db.get(CoachSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.account_id != aid:
        raise HTTPException(status_code=403, detail="Forbidden")

    proposals = extract_role_proposals(db, aid, session_id)

    # If the extractor returned nothing (LLM unhelpful, network blip,
    # conversation too short), preserve any pending proposals from a prior
    # run — silently wiping them on a no-op call would feel like the
    # feature broke. The replace semantics only fire when there is fresh
    # output to replace them with.
    if not proposals:
        # Re-hydrate the still-pending rows so the caller sees the current
        # state, not an empty list.
        existing = db.execute(
            select(CoachExtractionProposal)
            .where(
                CoachExtractionProposal.coach_session_id == session_id,
                CoachExtractionProposal.status == "pending",
            )
            .order_by(CoachExtractionProposal.created_at.desc())
        ).scalars().all()
        return _hydrate(db, list(existing))

    # Replace pending proposals from prior runs of this session — if the
    # user closes the drawer twice without new turns we want the latest
    # extraction to win, not duplicate cards. Resolved (accepted/rejected)
    # proposals stay for audit.
    db.execute(
        delete(CoachExtractionProposal).where(
            CoachExtractionProposal.coach_session_id == session_id,
            CoachExtractionProposal.status == "pending",
        )
    )

    rows: list[CoachExtractionProposal] = []
    for p in proposals:
        row = CoachExtractionProposal(
            id=uuid4(),
            account_id=aid,
            coach_session_id=session_id,
            **p,
        )
        db.add(row)
        rows.append(row)
    db.commit()
    for row in rows:
        db.refresh(row)
    return _hydrate(db, rows)


@router.get("/proposals", response_model=list[ProposalOut])
def list_proposals(
    aid: UUID = Depends(current_account_id),
    status: str = "pending",
    db: Session = Depends(get_db),
) -> list[ProposalOut]:
    if status not in {"pending", "accepted", "rejected", "expired"}:
        raise HTTPException(status_code=422, detail=f"Unknown status: {status}")
    rows = db.execute(
        select(CoachExtractionProposal)
        .where(
            CoachExtractionProposal.account_id == aid,
            CoachExtractionProposal.status == status,
        )
        .order_by(CoachExtractionProposal.created_at.desc())
    ).scalars().all()
    return _hydrate(db, list(rows))


@router.post("/proposals/{proposal_id}/accept", response_model=ProposalOut)
def accept_proposal(
    proposal_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> ProposalOut:
    p = db.get(CoachExtractionProposal, proposal_id)
    if not p or p.account_id != aid:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p.status != "pending":
        raise HTTPException(status_code=409, detail=f"Proposal is {p.status}, not pending")
    if p.target_table != "career_roles" or p.field != "summary_bullets":
        # Phase 1 only knows how to apply role bullet changes. Future
        # surfaces will branch here.
        raise HTTPException(
            status_code=422,
            detail=f"Cannot apply target_table={p.target_table} field={p.field} in Phase 1",
        )

    role = db.get(CareerRole, p.target_id)
    if not role or role.account_id != aid:
        raise HTTPException(status_code=410, detail="Target role no longer exists")

    bullets = list(role.summary_bullets or [])
    if p.intent == "add":
        if p.proposed_value:
            bullets.append(p.proposed_value)
    elif p.intent == "refine":
        if (
            p.target_index is not None
            and 0 <= p.target_index < len(bullets)
            and p.proposed_value
        ):
            bullets[p.target_index] = p.proposed_value
        else:
            raise HTTPException(
                status_code=410,
                detail="Target bullet no longer exists at the proposed index",
            )
    else:  # remove
        if p.target_index is not None and 0 <= p.target_index < len(bullets):
            bullets.pop(p.target_index)
        else:
            raise HTTPException(
                status_code=410,
                detail="Target bullet no longer exists at the proposed index",
            )

    role.summary_bullets = bullets
    role.user_edited_at = datetime.utcnow()
    p.status = "accepted"
    p.resolved_at = datetime.utcnow()
    db.commit()
    db.refresh(p)
    db.refresh(role)
    sync_career_base_doc(db, aid)
    return _proposal_to_out(p, role)


@router.post("/proposals/{proposal_id}/reject", response_model=ProposalOut)
def reject_proposal(
    proposal_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> ProposalOut:
    p = db.get(CoachExtractionProposal, proposal_id)
    if not p or p.account_id != aid:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p.status != "pending":
        raise HTTPException(status_code=409, detail=f"Proposal is {p.status}, not pending")
    p.status = "rejected"
    p.resolved_at = datetime.utcnow()
    db.commit()
    db.refresh(p)
    role = db.get(CareerRole, p.target_id) if p.target_table == "career_roles" else None
    return _proposal_to_out(p, role)
