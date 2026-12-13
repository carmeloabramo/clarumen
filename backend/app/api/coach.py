import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents import (
    LLM_USER_FACING_ERROR,
    BudgetExceeded,
    LLMError,
    get_prompt,
    safety,
    topic_classifier,
)
from app.agents import coach as coach_agent
from app.agents.coach_extractor import extract_proposals as run_extractor
from app.agents.coach_memory import (
    _CORE_CONTEXT,
    edit_fits_budget,
)
from app.agents.coach_wrapup import wrap_up_session
from app.api import coach_capture
from app.api.deps import (
    _quota_detail,
    account_in_good_standing,
    current_account,
    current_account_id,
    require_good_standing,
)
from app.db import get_db
from app.models.account import Account
from app.models.career_role import CareerRole
from app.models.coach_commitment import CoachCommitment
from app.models.coach_extraction import CoachExtractionProposal
from app.models.coach_memory import CoachMemory, CoachMemoryEntry
from app.models.coach_session import CoachSession
from app.services import (
    coach_playback,
    coach_tidy,
    injection_filter,
    profile_signals,
    rate_limit,
)
from app.services.agent_refusals import log_refusal
from app.services.coach_config import get_coach_config
from app.services.coach_library import save_synthesis_to_library
from app.services.proposal_apply import (
    _apply_achievement,
    _apply_master_cv_config,
    _apply_positioning_paragraph,
    _apply_role_bullet,
)
from app.services.quotas import QuotaExceeded, free_limits, is_free, reserve_quota

log = logging.getLogger(__name__)

# Fallback synthesis_kind per context — used when the LLM output doesn't
# include an explicit "kind" field (the offer_decision synthesis prompt
# does, but the directions synthesis predates the discriminator). Keeping
# this in sync with _SYNTHESIS_KIND_BY_CONTEXT in agents/coach.py: every
# new context adds its entry here in the same change so the fallback can't
# silently mislabel it as 'directions'.
_SYNTHESIS_KIND_FALLBACK = {
    "coach": "directions",
    "career_base": "directions",
    "offer_decision": "offer_decision",
    "promotion": "promotion",
    "negotiation": "negotiation",
    "role_fit": "role_fit",
}

# Shared pool for the per-turn topic check, which runs alongside the distress
# check (see `send_message`). Module-level so a turn doesn't spawn threads, and
# so a distressed turn returns without waiting for the unread topic verdict.
_CLASSIFIER_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="coach-classify")

router = APIRouter(prefix="/coach", tags=["coach"])


# API-level allowlist of contexts with a complete implementation chain
# (prompt template + synthesis dispatch + frontend renderer). The DB
# CHECK in migration 0045 is forward-looking; the API stays pinned to
# fully-shipped contexts. Phase 2 (promotion) added here atomically with
# its addendum + synthesis + /grow-here entry point + frontend renderer
# in migration 0047. Negotiation (B22) added with migration 0104 + the
# /negotiate-salary entry point. The DB is the floor; the API is the contract.
_ALLOWED_CONTEXTS = {
    "coach", "career_base", "offer_decision", "promotion", "negotiation", "role_fit",
}
#: Contexts docs/14-pricing.md has always listed as "Paywalled entirely":
#: "Promotion coach (/grow-here)" and "Offer-decision coach (/decide-offer)".
#: No gate implemented that until 2026-08-22 — all six contexts were open to
#: free accounts. Enforcing the documented intent, not a new decision.
#:
#: A subset of _ALLOWED_CONTEXTS rather than a separate list, so a context can
#: never be paid-gated without also being a valid context.
_PAID_CONTEXTS = {"promotion", "offer_decision"}

# Synthesis kinds the latest-closed-synthesis endpoint will surface.
# Mirrors the values written by /sessions/{id}/synthesize via the
# context→kind fallback table. Same allowlist discipline as
# _ALLOWED_CONTEXTS — keeps the GET filter from being an open string.
_ALLOWED_SYNTHESIS_KINDS = {"directions", "offer_decision", "promotion", "negotiation", "role_fit"}
# Closed vocabulary for synthesis_kind on response models (Batch 6 P2).
# Serialization fails loudly if the DB ever carries a kind outside the
# shipped set — same precedent as MasterCVOut.config_source (0138 review
# blocker). Keep in sync with _ALLOWED_SYNTHESIS_KINDS above (pinned by
# the negotiation wiring test) and the SynthesisKind union in
# frontend/src/types.ts.
SynthesisKind = Literal["directions", "offer_decision", "promotion", "negotiation", "role_fit"]


class LatestSynthesisOut(BaseModel):
    """Response shape for GET /coach/sessions/latest-closed-synthesis.
    Mirrors the TypeScript `LatestSynthesisResponse` in
    `frontend/src/types.ts`. `synthesis` is the raw JSONB blob and
    varies per kind (directions / offer_decision / promotion)."""

    session_id: UUID
    synthesis_kind: SynthesisKind
    synthesis: dict
    closed_at: datetime | None


class CoachSessionOut(BaseModel):
    id: UUID
    phase: str
    focus_notes: str
    messages: list
    synthesis: dict | None
    synthesis_kind: SynthesisKind | None
    status: str
    context: str
    title: str | None
    # The stage of the most recent assistant turn (one of goal / reality /
    # options / will / other). Derived server-side so the strip can light
    # up without scanning the messages JSONB on the client. `None` means
    # the session has no assistant turn yet.
    current_stage: str | None
    # B25 — per-session tone preference. NULL means "balanced base prompt
    # behaviour" (no extra directive block appended to the system prompt).
    tone: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CoachSessionSummaryOut(BaseModel):
    """List-item shape for GET /coach/sessions (P1 session history).

    Deliberately excludes the `messages` transcript and the `synthesis`
    JSONB — CoachSessionOut embeds both and is far too heavy for a list;
    the history detail view fetches the full session via
    GET /sessions/{id}. `has_synthesis` lets the list render a badge
    without shipping the payload."""

    id: UUID
    title: str | None
    context: str
    synthesis_kind: SynthesisKind | None
    has_synthesis: bool
    status: str
    created_at: datetime
    updated_at: datetime


class StartSessionIn(BaseModel):
    focus_notes: str = ""
    context: str = "coach"


class MessageIn(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


def _get_session_owned_by(db: Session, session_id: UUID, account_id: UUID) -> CoachSession:
    """Ownership-checked session lookup, status-agnostic by design.

    Returns the session in any state — 404 if it doesn't exist OR belongs to
    another account (collapsed to one 404 so a wrong-owner probe can't confirm
    that a session id exists). The read endpoint (GET /sessions/{id}) and
    the deliberately-idempotent /close both need closed sessions to
    resolve, so this never filters on status. Write paths that must reject
    a closed session call `_require_open` on the result.
    """
    session = db.get(CoachSession, session_id)
    # Collapse "doesn't exist" and "not yours" into a single 404, matching
    # jobs._job_for_account and career_base — a 403 for a wrong-owner session
    # would leak that the session id exists.
    if not session or session.account_id != account_id:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


def _require_open(session: CoachSession) -> None:
    """Write-path guard: a closed session must not accept new messages,
    syntheses, or library saves. Paired with the status-agnostic
    `_get_session_owned_by` so reads and the idempotent /close still
    resolve closed sessions, while writes fail loud with a 409."""
    if session.status != "open":
        raise HTTPException(
            status_code=409,
            detail={"code": "session_closed", "message": "This coaching session is closed."},
        )


def _require_coach_consent(account: Account) -> None:
    """GDPR Art. 9(2)(a) gate (migration 0200, docs/18 risks 2b + 2c).

    The coach is Art. 9 processing twice over: `agents/safety.py` classifies
    every message for distress signal, and `coach_sessions.messages` stores
    the text it reads for the life of the account. Both need an Art. 9(2)
    condition, and walking Art. 9(2) leaves only (a) explicit consent.

    Applied to the three write paths that create new coach processing —
    create, message, synthesize. **Reads are deliberately NOT gated**: a user
    who withdraws consent keeps access to their own history, which Art. 15
    requires and which withdrawal is not meant to take away. Withdrawal stops
    future processing; it is not an erasure request.

    403 rather than 402: this is a lawful-basis gate, not a billing one, and
    the frontend routes the two to different surfaces."""
    if account.coach_consent_at is None:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "coach_consent_required",
                "message": "Coaching needs your explicit consent before it can run.",
            },
        )


class CoachClientConfigOut(BaseModel):
    #: Playback mode (migration 0273): the client hides the synthesis offer
    #: card and side button, and starts the synthesis itself when a coach
    #: turn comes back `ready`.
    auto_synthesis: bool


@router.get("/config", response_model=CoachClientConfigOut)
def get_client_config(
    _: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> CoachClientConfigOut:
    return CoachClientConfigOut(auto_synthesis=get_coach_config(db).auto_synthesis)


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


@router.get("/sessions/latest-closed-synthesis", response_model=LatestSynthesisOut)
def latest_closed_synthesis(
    aid: UUID = Depends(current_account_id),
    kind: str = "directions",
    db: Session = Depends(get_db),
) -> LatestSynthesisOut:
    """Returns the most recently closed coach session's synthesis JSONB
    for the given synthesis_kind. Powers the "Get draft from coach"
    button on the Strategy Library positioning tab — see T2b in the
    May 16 audit ship plan. 404 when no closed session of that kind
    exists yet.
    """
    if kind not in _ALLOWED_SYNTHESIS_KINDS:
        raise HTTPException(status_code=422, detail=f"Unknown synthesis kind: {kind}")
    row = db.execute(
        select(CoachSession)
        .where(
            CoachSession.account_id == aid,
            CoachSession.status == "closed",
            CoachSession.synthesis_kind == kind,
            CoachSession.synthesis.is_not(None),
        )
        .order_by(CoachSession.updated_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="No closed synthesis")
    return LatestSynthesisOut(
        session_id=row.id,
        synthesis_kind=row.synthesis_kind or kind,
        synthesis=row.synthesis or {},
        closed_at=row.updated_at,
    )


# Statuses the list endpoint will filter on. `closed` is the default —
# the history index is the consumer — but `open` is allowed so a client
# can enumerate its live sessions across contexts without six /current
# round-trips.
_ALLOWED_LIST_STATUSES = {"open", "closed"}


@router.get("/sessions", response_model=list[CoachSessionSummaryOut])
def list_sessions(
    aid: UUID = Depends(current_account_id),
    status: str = "closed",
    context: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[CoachSessionSummaryOut]:
    """Session-history index (P1 'one coach'). Before this route existed,
    closed sessions were write-once-read-never: GET /sessions/{id} serves
    them fine, but nothing surfaced the ids after close.

    Column-select on purpose — loading full ORM rows would drag every
    session's messages + synthesis JSONB into memory per list render.
    Ordered by updated_at desc (== close order for closed sessions, the
    same ordering latest-closed-synthesis uses). Read-only,
    ownership-scoped in the WHERE clause, no subscription gate — same
    contract as GET /sessions/{id}. The WHERE is covered by
    ix_coach_sessions_account_status_context."""
    if status not in _ALLOWED_LIST_STATUSES:
        raise HTTPException(status_code=422, detail=f"Unknown status: {status}")
    if context is not None and context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {context}")
    conditions = [CoachSession.account_id == aid, CoachSession.status == status]
    if context is not None:
        conditions.append(CoachSession.context == context)
    rows = db.execute(
        select(
            CoachSession.id,
            CoachSession.title,
            CoachSession.context,
            CoachSession.synthesis_kind,
            CoachSession.synthesis.is_not(None).label("has_synthesis"),
            CoachSession.status,
            CoachSession.created_at,
            CoachSession.updated_at,
        )
        .where(*conditions)
        .order_by(CoachSession.updated_at.desc())
        .limit(limit)
    ).all()
    return [
        CoachSessionSummaryOut(
            id=r.id,
            title=r.title,
            context=r.context,
            synthesis_kind=r.synthesis_kind,
            has_synthesis=bool(r.has_synthesis),
            status=r.status,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.get("/sessions/{session_id}", response_model=CoachSessionOut)
def get_session(
    session_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> CoachSession:
    """Fetch a single session by id. Powers the role_fit handoff: the
    "Discuss with coach" button pre-creates a session, then RoleFitView /
    CoachChat adopt it by id rather than discovering/creating a second one.
    Declared after the static GET routes (/sessions/current,
    /sessions/latest-closed-synthesis) so those are matched before this
    catch-all UUID path. Read-only and ownership-gated; returns the
    caller's own session in any state (open or closed) — unlike
    /sessions/current it does not filter on status, so a synthesized or
    closed session resolves too. No subscription gate."""
    return _get_session_owned_by(db, session_id, aid)


@router.post("/sessions", response_model=CoachSessionOut)
def create_session(
    body: StartSessionIn,
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> CoachSession:
    aid = account.id
    _require_coach_consent(account)
    if body.context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {body.context}")
    # Checked at CREATION, the single point where a context is chosen — every
    # later call resolves the context from the stored row, so one gate here
    # covers messaging, synthesis and close without repeating itself.
    if body.context in _PAID_CONTEXTS and is_free(account):
        raise HTTPException(
            status_code=402,
            detail={
                "code": "quota_exceeded",
                "kind": f"coach_context_{body.context}",
                "used": 0,
                "limit": 0,
                "message": "This coaching context is a Pro feature.",
            },
        )
    # Seed the session title from focus_notes for the visible-scaffolding
    # header. Empty focus_notes → NULL → frontend shows the i18n
    # "Untitled session" fallback. The user can rename via the title edit
    # control on the chat header. 60 chars covers typical inputs without
    # truncating sentences awkwardly mid-word for one-liner focus_notes.
    seeded_title = body.focus_notes.strip()[:60] or None
    session = CoachSession(
        id=uuid4(),
        account_id=aid,
        focus_notes=body.focus_notes,
        messages=[],
        phase="chat",
        status="open",
        context=body.context,
        title=seeded_title,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    # Tidy-up cards (duplicate jobs, stale notes, unanswered preference
    # suggestions). Best effort: a failure here must never block a session.
    try:
        if coach_tidy.offer(db, session):
            db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("coach tidy offer failed for session %s", session.id)

    # B18 funnel event. Mirrors coach_message_sent fire-and-forget shape further
    # down in this file. Admin Funnel page derives first_coach_session via
    # MIN(created_at) per (account_id, event).
    from app.services.analytics import track
    track(
        "coach_session_started",
        account_id=aid,
        properties={"context": session.context},
    )

    return session


def _sse_event(event_name: str, data: dict) -> bytes:
    """Encode an SSE event frame. The trailing blank line is part of
    the wire protocol and must be sent verbatim or the client never
    flushes the event."""
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


@router.post("/sessions/{session_id}/message")
async def send_message(
    session_id: UUID,
    body: MessageIn,
    request: Request,
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream a coach turn as Server-Sent Events.

    Wire protocol — three event names:
      - `event: delta`  data: {"text": "<chunk>"}  — incremental text.
      - `event: done`   data: {"stage": "<label>", "message_index": N,
                                "title": "<value or null>"}
        Emitted once after the assistant message is persisted. The
        client uses this to finalise the optimistic message and snap
        the stage strip to the new value.
      - `event: error`  data: {"code": "...", "message": "..."}
        Mid-stream failure. The client rolls back the optimistic user
        message and renders the same CoachErrorBanner shape it would
        for a sync 4xx/5xx.

    Pre-stream guards (turn cap, topic classifier, auth) raise
    HTTPException before opening the stream — content-type stays JSON
    for those, matching the pre-streaming contract.
    """
    aid = account.id
    _require_coach_consent(account)
    session = _get_session_owned_by(db, session_id, aid)
    _require_open(session)

    # Free coach conversation was the last unbounded exposure (0197): the quota
    # sat on SYNTHESIS, not on messages, so unlimited turns rode behind nothing
    # but the 30/hr burst cap — $2.16-3.46 per hour sustained at the measured
    # per-turn cost. Reserved BEFORE the LLM call and before the topic
    # classifier, so an abandoned or off-topic turn still counts; otherwise the
    # cap is trivially bypassed by never finishing a turn.
    try:
        turns_used = reserve_quota(db, aid, "coach_turns", account=account)
        db.commit()
    except QuotaExceeded as e:
        raise HTTPException(status_code=402, detail=_quota_detail(e)) from e
    # Free coach messages left AFTER this one (None = unmetered). Playback mode
    # uses it so a free user sees the directions before the allowance runs out.
    turns_left: int | None = (
        free_limits(db)["coach_turns"] - turns_used if is_free(account) else None
    )

    # Bucket B B6 — per-account hour cap. Sits before the topic classifier
    # so an attacker can't burn Haiku budget on a tight loop of off-topic
    # turns. After the session existence check so 404 still fires first.
    rate_limit.check_keyed("heavy_llm", str(aid), max_calls=30, window_seconds=3600)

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

    msgs = list(session.messages)
    msgs.append({"role": "user", "content": body.content})

    def _classify_turn() -> bool:
        """Distress + topic gates. Both are synchronous Haiku calls (up to
        ~15 s each on a slow upstream), and this endpoint is `async def`
        because it streams — run inline they blocked the event loop, i.e.
        every other request from every user, health check included. So the
        pair runs on the threadpool (see the `run_in_threadpool` call below);
        the request's `db` session is only ever touched by one thread at a
        time because the coroutine is suspended while this runs. Returns the
        distress verdict; raises the off-topic 422 itself."""
        # Layer 0 (ordering fix, 2026-08-04 audit): distress outranks scope.
        # A message that is BOTH distressed and off-topic must reach the
        # crisis handoff, not die on a 422 refusal. Classified once here —
        # the verdict is threaded into coach_turn_stream via `distress=` so
        # it doesn't re-run `_detect_distress` on the same messages.
        # Distress and topic run in PARALLEL (2026-12-05): each is a Haiku
        # call of up to ~15 s, and sequentially they added up before the first
        # streamed token. Both prompts are read from `db` here, on this
        # thread; the worker threads then make only the HTTP calls and never
        # touch the request's Session. Distress still wins: the topic verdict
        # is ignored when distress fires.
        safety_prompt = safety.resolve_prompt(db)
        topic_prompt = topic_classifier.resolve_prompt(db)

        # Layer 2: topic classifier — block off-topic messages before invoking Opus.
        # Pass the prior assistant turn (if any) so the classifier can judge short
        # user replies in context. Without it, "building and learning" reads as
        # an ambiguous fragment; with the coach's preceding "What energizes you?"
        # it's an obvious career answer. See migration 0134 + the 2026-05-31 ADR
        # on the conversational-continuation rule. Its verdict is ignored when
        # distressed — see Layer 0 above.
        prior_assistant_turn: str | None = None
        for m in reversed(list(session.messages)):
            if isinstance(m, dict) and m.get("role") == "assistant":
                content = m.get("content")
                if isinstance(content, str) and content.strip():
                    prior_assistant_turn = content
                    break
        def _topic_verdict() -> dict:
            return topic_classifier.classify(
                body.content, prior_assistant_turn=prior_assistant_turn, prompt=topic_prompt,
                account_id=account.id,
            )

        topic_future = _CLASSIFIER_POOL.submit(_topic_verdict)
        distressed = coach_agent._detect_distress(
            None, msgs, prompt=safety_prompt, account_id=account.id
        )
        if not distressed:
            # The topic verdict is read ONLY here, so a distressed message can
            # never be scope-refused whatever the classifier said. When
            # distressed, the topic call finishes in the background unread.
            verdict = topic_future.result()
            if not verdict.get("on_topic", True):
                # Capture session + the coach's preceding turn so a later "safe"
                # moderation label is eval-ready (topic eval format is prior+user).
                log_refusal(
                    db, aid, "coach", body.content, "off_topic", verdict,
                    coach_session_id=session.id,
                    prior_assistant_turn=prior_assistant_turn,
                )
                # Code + reason only: the frontend owns the wording, translated
                # per reason (the old hardcoded English `message` overrode the
                # i18n string for IT/ES/FR users). `app_help` renders a help
                # card linking to /help rather than a refusal.
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "off_topic",
                        "reason": verdict.get("reason", "other_off_topic"),
                    },
                )
        return distressed

    distressed = await run_in_threadpool(_classify_turn)

    user_content = body.content
    session_context = session.context
    session_tone = session.tone
    final_session_id = session.id

    # Playback mode (services/coach_playback.py): the addendum plus per-turn
    # notes, appended as uncached system blocks after the context addendum.
    # A free user whose one synthesis is already spent can't get a playback:
    # no marker, no forced last turn (it would only hit a 402). They keep the
    # manual path, which shows the upgrade prompt.
    can_synthesize = (
        not is_free(account)
        or (account.lifetime_coach_sessions or 0) < free_limits(db)["coach_sessions"]
    )
    playback_active = (
        coach_playback.is_active(cfg.auto_synthesis, session_context) and can_synthesize
    )
    has_synthesis = session.synthesis is not None
    extra_blocks: list[str] = []
    if playback_active:
        extra_blocks.append(get_prompt(db, coach_playback.PLAYBACK_PROMPT_KIND))
        for note in (
            coach_playback.shown_directions_note(session.synthesis),
            coach_playback.depth_hint_note(msgs),
            coach_playback.turns_left_note(turns_left, has_synthesis),
        ):
            if note:
                extra_blocks.append(note)

    # Tidy-up cards open on this session: the coach may mention them once.
    tidy_block = (
        coach_tidy.addendum_block(db, session)
        if session_context in coach_tidy.CONTEXTS
        else None
    )
    if tidy_block:
        extra_blocks.append(tidy_block)

    async def event_generator():
        # Local bindings so we don't capture the outer `db`/`session`
        # SQLAlchemy refs across the await boundary — those are bound
        # to the request's get_db() lifespan and are safe to use here
        # because StreamingResponse runs inside the same request scope.
        nonlocal msgs

        try:
            assistant_text_chunks: list[str] = []
            final_stage: str | None = None
            # Side-channel populated by `call_stream` after the stream
            # closes — carries `stop_reason` + a `truncated` bool so we
            # can flag max_tokens cutoffs in the SSE `done` event.
            stream_meta: dict[str, object] = {}

            async for delta, stage in coach_agent.coach_turn_stream(
                db, aid, msgs, context=session_context, tone=session_tone,
                meta=stream_meta, distress=distressed,
                extra_blocks=extra_blocks or None,
            ):
                # The consumer disconnected — close the upstream
                # Anthropic stream by returning from the generator.
                # `call_stream`'s `finally` block records usage with
                # whatever tokens accumulated; the session.messages
                # row stays unchanged because we haven't committed.
                if await request.is_disconnected():
                    return

                if delta:
                    assistant_text_chunks.append(delta)
                    yield _sse_event("delta", {"text": delta})

                if stage is not None:
                    # Final tuple — accumulate any trailing text + the
                    # stage label, then persist atomically below.
                    final_stage = stage

            if final_stage is None:
                # `coach_turn_stream` always yields a final tuple with
                # a non-None stage on success. Reaching here means the
                # iterator exited without that — treat as an LLM error.
                raise LLMError("coach_turn_stream exited without final stage")

            assistant_text = "".join(assistant_text_chunks)
            if not assistant_text:
                raise LLMError("Empty coach response after streaming")

            # Persist user + assistant atomically. Re-fetch the session
            # to pick up any title rename (PATCH /title) the user may
            # have issued mid-stream. NOTE: this re-fetch is NOT a
            # concurrency guard — two concurrent /message requests on
            # the same session (e.g. double-click, duplicated tab) can
            # still silently overwrite each other's `messages` JSONB.
            # At single-user scale this is acceptable; a real fix would
            # be `with_for_update()` here OR an optimistic-lock column
            # on `coach_sessions`. Revisit if/when the multi-tab race
            # becomes a real complaint.
            fresh = db.get(CoachSession, final_session_id)
            if fresh is None:
                raise LLMError("Session disappeared mid-stream")
            persisted = list(fresh.messages or [])
            persisted.append({"role": "user", "content": user_content})
            assistant_msg: dict = {
                "role": "assistant",
                "content": assistant_text,
                "stage": final_stage,
            }
            # Persist the truncation marker (stop_reason='max_tokens') so the
            # frontend's inline notice + Continue affordance survive a session
            # resume — previously the flag lived only in the SSE done event
            # and a reload made the cut-off turn look complete.
            if stream_meta.get("truncated"):
                assistant_msg["truncated"] = True
            # Never on a distress handoff: that turn bypasses the model, so it
            # has no marker, and the last-turn rule must not fire either.
            ready_source = None if distressed else coach_playback.decide_ready(
                active=playback_active,
                marker=bool(stream_meta.get("ready")),
                has_synthesis=fresh.synthesis is not None,
                turns_left=turns_left,
                messages=msgs,
            )
            if ready_source:
                # Persisted so a resumed session still knows where the
                # directions belong in the conversation.
                assistant_msg["ready"] = True
            persisted.append(assistant_msg)
            fresh.messages = persisted
            fresh.updated_at = datetime.now(UTC)
            db.commit()

            from app.services.analytics import track
            track(
                "coach_message_sent",
                account_id=aid,
                properties={"turn_count_after": len(persisted) // 2},
            )
            if ready_source:
                track(
                    "coach_ready_marker",
                    account_id=aid,
                    properties={
                        "source": ready_source,
                        "turn_count": len(persisted) // 2,
                    },
                )

            yield _sse_event("done", {
                "stage": final_stage,
                "message_index": len(persisted) - 1,
                "title": fresh.title,
                # Truncation flag — true when Anthropic returned
                # stop_reason='max_tokens' (the turn was cut off mid-
                # response). Frontend shows a small inline notice on
                # the affected bubble. Defaults to false for backward-
                # compat with the prior wire format.
                "truncated": bool(stream_meta.get("truncated", False)),
                # Playback mode: start the synthesis now (trigger=auto).
                "ready": bool(ready_source),
            })

        except BudgetExceeded as e:
            log_refusal(db, aid, "coach", user_content, "budget_exceeded")
            yield _sse_event("error", {
                **e.payload(),
            })
        except LLMError as e:
            # Don't leak Anthropic error detail to clients; log for ops.
            log.warning("LLM stream failed: %s", e, exc_info=True)
            yield _sse_event("error", {
                "code": "llm_error",
                "message": LLM_USER_FACING_ERROR,
            })
        except Exception:
            log.exception("Unexpected error in coach stream")
            yield _sse_event("error", {
                "code": "internal",
                "message": LLM_USER_FACING_ERROR,
            })

    # X-Accel-Buffering disables nginx buffering; Cloudflare honours
    # Cache-Control: no-cache + Connection: keep-alive for streaming
    # text/event-stream responses. Content-Encoding stays default
    # (no gzip) because compression buffers the response body.
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _store_depth_hint(
    db: Session, session_id: UUID, result: dict, fallback: str
) -> None:
    """Record a failed playback's hint on the latest ready assistant message.
    Never raises: losing the hint only loses a nicer next question."""
    try:
        fresh = db.get(CoachSession, session_id)
        if fresh is None:
            return
        hint = str(result.get("user_hint") or "").strip() or fallback
        messages = [dict(m) if isinstance(m, dict) else m for m in (fresh.messages or [])]
        for m in reversed(messages):
            if isinstance(m, dict) and m.get("role") == "assistant":
                m["depth_hint"] = hint[:400]
                break
        else:
            return
        fresh.messages = messages
        db.commit()
    except Exception:
        log.warning("could not store playback depth hint", exc_info=True)
        db.rollback()


def _build_depth_message(result: dict, session_context: str, session_id: UUID) -> str:
    """Extract the user-facing message for an `insufficient_depth` result.
    v3 prompts (post-migration 0136) emit `user_hint`; older prompts emit
    only `{"error": "insufficient_depth"}` and we fall back to the
    per-context static message. Shared between the sync `coach_synthesize`
    callers (tests, batch jobs) and the streaming SSE path below.
    """
    v3_hint = result.get("user_hint")
    directions_attempted = result.get("directions_attempted")
    if isinstance(directions_attempted, list) and directions_attempted:
        try:
            summary = [
                {
                    "frame": d.get("frame"),
                    "quotes": d.get("quotes_found"),
                    "blocked_by": d.get("blocked_by"),
                }
                for d in directions_attempted
                if isinstance(d, dict)
            ]
            log.info(
                "synthesis.insufficient_depth session=%s context=%s directions=%s",
                session_id, session_context, summary,
            )
        except Exception:  # pragma: no cover — defensive only
            pass
    if isinstance(v3_hint, str) and v3_hint.strip():
        return v3_hint.strip()
    if session_context == "offer_decision":
        return (
            "Not enough of your own words yet for a grounded recommendation. Keep "
            "chatting — the coach will produce a synthesis once you've named at "
            "least 3 decision criteria and at least one fear or regret per offer."
        )
    if session_context == "promotion":
        return (
            "Not enough of your own words yet for a grounded development plan. Keep "
            "chatting — the coach will produce a plan once you've named your target "
            "role, at least one capability gap, and at least one key stakeholder."
        )
    if session_context == "negotiation":
        return (
            "Not enough of your own words yet for a grounded negotiation plan. Keep "
            "chatting — the coach will produce a plan once you've named the offer "
            "numbers, your walk-away point, and at least one priority beyond base salary."
        )
    return (
        "Not enough of your own words yet to ground a synthesis. The coach needs "
        "at least two distinct moments where you describe — in your own words, "
        "in full sentences — what you want, what's working, or what's not. Short "
        "replies and one-word answers don't give the synthesis enough to quote "
        "from. Try sharing one specific moment or example in 2-3 sentences and "
        "ask the coach to try again."
    )


@router.post("/sessions/{session_id}/synthesize")
async def synthesize_session(
    session_id: UUID,
    request: Request,
    # How the synthesis was started: `auto` = playback mode (the coach turn
    # came back ready; the session stays in chat), `offer` = the inline offer
    # card, `button` = the side button / program views (default, old clients).
    trigger: Literal["auto", "offer", "button"] = "button",
    aid: UUID = Depends(current_account_id),
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream the synthesis as Server-Sent Events.

    Closes the eight-commit 2026-06-01 timeout-extension cycle. Previously
    a synchronous `POST` that blocked for 90-250s waiting on Opus 4.7 +
    thinking_effort=medium to emit a full JSON synthesis — every layer of
    the proxy/httpx/SDK-retry stack timed out at one boundary or another.
    Now: raw text deltas stream through `call_stream`, keeping the proxy
    connection alive with real bytes. The frontend discards delta content
    (synthesis is JSON, not user-facing prose); only the final `done` event
    matters for display.

    Wire protocol — three event names (mirrors `send_message` shape):
      - `event: delta` data: {"text": "<chunk>"} — proxy-keepalive only.
      - `event: done`  data: {"session": <CoachSessionOut shape>} —
        emitted once after the synthesis is parsed, persisted, and the
        `coach_synthesis_completed` funnel event has fired.
      - `event: error` data: {"code": "...", "message": "..."} —
        pre-stream guards (404, budget) AND mid-stream LLMError /
        insufficient_depth all flow through this single error path. The
        frontend's `coachErrors.ts` maps the code to the right banner.

    Pre-stream guards (auth, session existence) raise HTTPException before
    opening the stream — content-type stays JSON for those.
    """
    _require_coach_consent(account)
    session = _get_session_owned_by(db, session_id, aid)
    _require_open(session)

    # Playback mode is idempotent: a retry after the directions were already
    # produced (e.g. the connection dropped after the commit) returns them
    # instead of reserving a second unit and re-running the Sonnet call.
    if trigger == "auto" and session.synthesis is not None:
        existing = CoachSessionOut.model_validate(session).model_dump(mode="json")

        async def _already_done():
            yield _sse_event("done", {"session": existing})

        return StreamingResponse(
            _already_done(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # Same per-account hour cap as send_message — synthesize is the most
    # expensive call in the product (Opus, thinking, 16k max_tokens) and
    # shares the heavy_llm bucket so a user can't loop either endpoint
    # independently. After the session existence check so 404 fires first.
    rate_limit.check_keyed("heavy_llm", str(aid), max_calls=30, window_seconds=3600)

    # Free-tier quota: counted per synthesis (a lifetime allowance), not per session —
    # otherwise a free user opens N sessions and extracts N syntheses
    # (docs/14-pricing.md, "Coach gating"). Claimed here in the pre-stream
    # guard section so the 402 is a plain JSON response; once the stream is
    # open the only channel is an SSE error event.
    #
    # Refund is automatic and needs no extra code: the increment is uncommitted
    # until the generator's single db.commit() on the success path. Every
    # failure route below (insufficient_depth, BudgetExceeded,
    # SynthesisTruncated, LLMError, unexpected) yields an SSE error WITHOUT
    # committing, so db.close() discards the claim. A free user who never
    # receives a synthesis keeps their allowance.
    try:
        reserve_quota(db, aid, "coach_sessions", account=account)
    except QuotaExceeded as e:
        raise HTTPException(status_code=402, detail=_quota_detail(e)) from e

    msgs = list(session.messages)
    session_context = session.context
    final_session_id = session.id

    async def event_generator():
        try:
            result: dict | None = None
            async for delta, parsed in coach_agent.coach_synthesize_stream(
                db, aid, msgs, context=session_context,
            ):
                # Consumer disconnected — close upstream Anthropic stream
                # by exiting the generator. `call_stream`'s `finally`
                # records usage with whatever tokens accumulated.
                if await request.is_disconnected():
                    return

                if delta:
                    # The agent-layer `coach_synthesize_stream` already
                    # accumulates internally and runs `_extract_json` on
                    # its own copy before yielding the final `(_, parsed)`
                    # tuple. We forward each delta to the proxy purely
                    # for keepalive — no need to keep our own copy.
                    yield _sse_event("delta", {"text": delta})

                if parsed is not None:
                    result = parsed

            if result is None:
                raise LLMError("coach_synthesize_stream exited without final result")

            # Safety first: distress detected over the transcript. Surface the
            # crisis handoff through the same error channel and persist NO
            # synthesis. The frontend's coachErrors.ts maps this code to the
            # crisis banner (server-provided message carries the resources).
            if isinstance(result, dict) and result.get("error") == "distress_detected":
                yield _sse_event("error", {
                    "code": "distress_detected",
                    "message": result.get("message", ""),
                })
                return

            # Translate insufficient_depth into a structured SSE error
            # frame. The frontend's coachErrors.ts handles the code.
            if isinstance(result, dict) and result.get("error") == "insufficient_depth":
                depth_message = _build_depth_message(result, session_context, final_session_id)
                from app.services.analytics import track
                track(
                    "coach_synthesis_insufficient_depth",
                    account_id=aid,
                    properties={"context": session_context, "trigger": trigger},
                )
                if trigger == "auto":
                    # Playback mode: no error banner. The hint is stored on the
                    # ready message (the coach weaves it into its next question
                    # and the client shows it as a coach note), and the marker
                    # pauses for a few user turns (coach_playback.py).
                    # Roll back FIRST so the reserved coach_sessions unit is
                    # released, then commit only the hint.
                    db.rollback()
                    _store_depth_hint(db, final_session_id, result, depth_message)
                yield _sse_event("error", {
                    "code": "insufficient_depth",
                    "message": depth_message,
                })
                return

            # Success path — re-fetch the session to pick up any concurrent
            # title rename, persist synthesis + kind + phase, fire the
            # B18 funnel event, then emit the done frame with the full
            # CoachSessionOut shape.
            fresh = db.get(CoachSession, final_session_id)
            if fresh is None:
                raise LLMError("Session disappeared mid-stream")
            fresh.synthesis = result
            emitted_kind = result.get("kind") if isinstance(result, dict) else None
            fresh.synthesis_kind = emitted_kind or _SYNTHESIS_KIND_FALLBACK.get(
                fresh.context, "directions"
            )
            # Playback mode keeps the conversation going: the directions are
            # shown in the chat and the coach checks resonance next turn.
            if trigger != "auto":
                fresh.phase = "synthesis"
            fresh.updated_at = datetime.now(UTC)
            db.commit()
            db.refresh(fresh)

            from app.services.analytics import track
            directions = result.get("directions", []) if isinstance(result, dict) else []
            track(
                "coach_synthesis_completed",
                account_id=aid,
                properties={
                    "context": fresh.context,
                    "kind": fresh.synthesis_kind,
                    "directions_count": len(directions) if isinstance(directions, list) else 0,
                    "trigger": trigger,
                },
            )

            # Serialise via CoachSessionOut so the wire shape matches the
            # prior sync endpoint's response exactly. Frontend consumers
            # need the full session — synthesis JSONB, synthesis_kind,
            # phase, status, messages, title, stage — to hydrate without
            # a follow-up GET.
            session_payload = CoachSessionOut.model_validate(fresh).model_dump(mode="json")
            yield _sse_event("done", {"session": session_payload})

        except BudgetExceeded as e:
            # Release the reserved coach_sessions unit FIRST: log_refusal
            # commits on this session, which would otherwise spend the free
            # allowance on a synthesis that never ran.
            db.rollback()
            log_refusal(db, aid, "coach", "<synthesize>", "budget_exceeded")
            yield _sse_event("error", {
                **e.payload(),
            })
        # Must precede the LLMError handler — SynthesisTruncated subclasses
        # it. Empty message: the frontend maps this code to a localized
        # retry default (careerCoach.errors.synthesisTruncated).
        except coach_agent.SynthesisTruncated as e:
            log.warning("synthesis truncated: %s", e)
            yield _sse_event("error", {
                "code": "synthesis_truncated",
                "message": "",
            })
        except LLMError as e:
            log.warning("LLM call failed: %s", e, exc_info=True)
            yield _sse_event("error", {
                "code": "llm_error",
                "message": LLM_USER_FACING_ERROR,
            })
        except Exception:
            log.exception("Unexpected error in synthesis stream")
            yield _sse_event("error", {
                "code": "internal",
                "message": LLM_USER_FACING_ERROR,
            })

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sessions/{session_id}/close")
def close_session(
    session_id: UUID,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> dict:
    aid = account.id
    session = _get_session_owned_by(db, session_id, aid)
    session.status = "closed"
    session.updated_at = datetime.now(UTC)
    db.commit()
    # Closing is always allowed — a user who withdrew coach consent must
    # still be able to end an open session. What withdrawal stops is the
    # *processing* below: compaction and commitment capture both send the
    # transcript to the model (Art. 9, see `_require_coach_consent`).
    if account.coach_consent_at is None:
        return {"ok": True}
    # `db.refresh` is **best-effort, not a concurrency guarantee**. It
    # re-reads the row so any committed `/synthesize` write that landed
    # before this point flows into the compactor. But a `/synthesize`
    # commit that races *between* this refresh and the compaction read
    # (or a `/message` stream that commits its final `messages` append
    # after our refresh but before we run) will be missed by the first
    # compaction. No data loss: the session's fold watermark (0224) then
    # trails its content, so the daily fold sweep folds the missed turns
    # or synthesis. We deliberately do
    # NOT `with_for_update()` here — serialising close against synth /
    # message would add round-trips on the hot path for a quality-of-
    # digest defect, not a correctness one. Same single-user-scale
    # trade-off documented for the streaming re-fetch race in
    # `send_message`. Postmortem 2026-05-19 (d0a9054) — B1.
    db.refresh(session)
    # Fold the just-closed session into the rolling per-context memory
    # digest. Inline (one Haiku call, ~1-2s) — accepted latency given
    # we already do a synthesis call inline at higher cost. Wrap in
    # try/except: a compaction failure MUST NOT block the close path.
    # A failure is counted on the session and the daily fold sweep
    # (`fold_pending_sessions`, migration 0224) retries it.
    #
    # The same wrap-up captures the closing commitment (C-P1-10): one Haiku
    # call for both since 0229, falling back to the separate commitment call
    # when that can't be used. Memory and commitment still fail independently,
    # and neither may block the close — see agents/coach_wrapup.py.
    wrap_up_session(db, aid, session.context, session)
    return {"ok": True}


class SaveToLibraryIn(BaseModel):
    """Drafts as reviewed/edited on the synthesis screen. `cv_md_by_slot`
    is keyed by direction slot (slot_1..slot_3); missing keys fall back to
    the stored synthesis `cv_md` for that direction. Since coach_synthesis
    v7 (0253) neither exists for new sessions: those slots are saved empty
    and returned in `compose_slots`."""

    cv_md_by_slot: dict[str, str] = Field(default_factory=dict)
    achievements_md: str = ""
    positioning_md: str = ""


@router.post("/sessions/{session_id}/save-to-library")
def save_session_to_library(
    session_id: UUID,
    body: SaveToLibraryIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    """Atomic save of a directions synthesis into the strategy library.

    Replaces the frontend's previous five parallel PUTs (3x master-cv +
    achievements + positioning), which left three inconsistencies behind
    (2026-06-05 bug): slot role config never written, `composed_at` never
    set (instant stale banner — the save itself bumps the positioning/
    achievements timestamps that staleness compares against), and the
    session left open in phase='synthesis' (coach stuck on the review
    view; memory compaction skipped).

    One transaction writes the slots + both docs and closes the session.
    Every timestamp gets the SAME Python `now`, assigned explicitly — the
    docs' `updated_at` is `onupdate=func.now()` (DB clock), and clock skew
    vs a Python-set `composed_at` would re-trigger the stale banner.
    `_master_cv_is_stale` compares with strict `>`, so equal timestamps
    read as fresh.

    No LLM call → no subscription gate / rate limit, matching the PUT
    endpoints this replaces. Since coach_synthesis v7 (0253) the CVs are
    composed after this call, slot by slot, by the client.

    Validation + mutation + commit + injection audit live in
    `services/coach_library.py::save_synthesis_to_library` (P1-15, Batch 5);
    this route keeps the transport concerns: session lookup, analytics,
    memory compaction.
    """
    session = _get_session_owned_by(db, session_id, aid)
    _require_open(session)
    slots_saved, compose_slots = save_synthesis_to_library(
        db,
        aid,
        session,
        cv_md_by_slot=body.cv_md_by_slot,
        achievements_md=body.achievements_md,
        positioning_md=body.positioning_md,
        default_kind=_SYNTHESIS_KIND_FALLBACK.get(session.context, "directions"),
    )

    from app.services.analytics import track
    track(
        "coach_synthesis_saved",
        account_id=aid,
        properties={"context": session.context, "slots": slots_saved},
    )

    # Fold the closed session into the rolling per-context memory digest —
    # same best-effort contract as `close_session`: a compaction failure
    # MUST NOT fail a save that already committed.
    # Same wrap-up as `close_session`: memory plus the closing commitment
    # (C-P1-10), best-effort, never failing a save that already committed.
    db.refresh(session)
    wrap_up_session(db, aid, session.context, session)

    # compose_slots: saved slots without a CV yet (coach_synthesis v7 no longer
    # writes one). The client runs POST /strategy/master-cvs/{slot}/compose
    # for each, which is free for this first compose of a coach-built slot.
    return {"ok": True, "slots_saved": slots_saved, "compose_slots": compose_slots}


class TitleIn(BaseModel):
    title: str = Field(..., max_length=120)

    @field_validator("title")
    @classmethod
    def _strip_and_require_nonempty(cls, v: str) -> str:
        # Strip-before-length-check: a payload of "   " (whitespace
        # only) must fail validation rather than persist as an empty
        # string. Pydantic's `min_length=1` alone passes "   " because
        # the raw length is 3; we need post-strip enforcement.
        stripped = v.strip()
        if not stripped:
            raise ValueError("title must not be empty or whitespace-only")
        return stripped


@router.patch("/sessions/{session_id}/title", response_model=CoachSessionOut)
def rename_session(
    session_id: UUID,
    body: TitleIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> CoachSession:
    """Rename a coach session. The validator on TitleIn already stripped
    + length-checked the input, so we persist `body.title` as-is.
    Allowed on open AND closed sessions (users may rename a session
    post-synthesis from history)."""
    session = db.get(CoachSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.account_id != aid:
        raise HTTPException(status_code=404, detail="Session not found")
    session.title = body.title
    session.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(session)
    return session


# Derived from the agent's source-of-truth dict so adding a fourth
# tone only requires editing `_TONE_DIRECTIVES` (and the DB CHECK
# constraint in a new migration — the chain-drift test surfaces a
# missing migration). The B25 review nit flagged that a hand-maintained
# frozenset here would become a third place to remember.
_ALLOWED_TONES: frozenset[str] = frozenset(coach_agent._TONE_DIRECTIVES.keys())


class ToneIn(BaseModel):
    # Nullable on purpose — NULL means "use the base prompt without a
    # tone directive block." The DB CHECK constraint (migration 0103)
    # enforces the same enum at the storage layer.
    tone: str | None = Field(default=None, max_length=40)

    @field_validator("tone")
    @classmethod
    def _validate_tone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v not in _ALLOWED_TONES:
            raise ValueError(
                f"tone must be one of {sorted(_ALLOWED_TONES)} or null"
            )
        return v


@router.patch("/sessions/{session_id}/tone", response_model=CoachSessionOut)
def set_session_tone(
    session_id: UUID,
    body: ToneIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> CoachSession:
    """B25 — set the per-session tone preference. NULL clears the
    preference (back to base-prompt behaviour). Allowed on open
    sessions only — changing tone on a closed (synthesised) session
    has no effect because no more turns will fire. The frontend hides
    the selector when the session is closed."""
    session = db.get(CoachSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.account_id != aid:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.status != "open":
        raise HTTPException(
            status_code=409,
            detail="Cannot change tone on a closed session",
        )
    session.tone = body.tone
    session.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(session)
    return session


# ──────────────────────────────────────────────────────────────────────────
# Coach memory — rolling cross-session digest, read-only this ship
# ──────────────────────────────────────────────────────────────────────────


class CoachMemoryEntryOut(BaseModel):
    """One memory entry. `id` and `pinned` are the primitives the deferred
    'AI memory UX layer' needs for forget / pin / edit — that roadmap item was
    blocked precisely because memory used to be one opaque column."""

    id: UUID
    text: str
    pinned: bool
    updated_at: datetime
    # Migration 0225: when the line was last confirmed, and when a time-bound
    # line stops being true (None for most lines).
    observed_at: date | None = None
    valid_until: date | None = None
    # Plan Step 2 (2026-09-06): where this line came from. Sessions retention
    # has deleted are skipped, so the count can be lower than the id list.
    source_session_count: int = 0
    source_sessions: list["CoachMemorySourceOut"] = []


class CoachMemorySourceOut(BaseModel):
    id: UUID
    title: str | None
    closed_at: datetime | None


class CoachMemoryOut(BaseModel):
    """Response shape for GET /coach/memory.

    `digest_md` is kept as a rendered join of `entries` rather than the stored
    column (which nothing writes after migration 0193) so existing clients keep
    working while gaining the per-entry ids. Still read-only — no edit/forget
    endpoint yet."""

    digest_md: str
    entries: list[CoachMemoryEntryOut]
    updated_at: datetime
    source_session_count: int
    context: str


@router.get("/memory", response_model=CoachMemoryOut)
def get_coach_memory(
    aid: UUID = Depends(current_account_id),
    context: str = "coach",
    db: Session = Depends(get_db),
) -> CoachMemoryOut:
    """Return the per-context coach memory digest. 404 when the user
    has not closed any session in this context yet.

    Also accepts the `_core` sentinel: the account-wide "core facts"
    digest the compactor writes as a side effect of every per-context
    compaction (agents/coach_memory.py). Surfaced read-only HERE only —
    `_core` is deliberately NOT in _ALLOWED_CONTEXTS, so session routes
    can never accept it as a context."""
    if context != _CORE_CONTEXT and context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {context}")
    # Keyed on ENTRIES, not digest_md. The old guard 404'd on an empty
    # digest_md, which migration 0193 stops writing — leaving it would have
    # 404'd every memory fetch for every user the moment 0193 landed.
    entries = list(
        db.execute(
            select(CoachMemoryEntry)
            .where(
                CoachMemoryEntry.account_id == aid,
                CoachMemoryEntry.context == context,
            )
            .order_by(CoachMemoryEntry.created_at, CoachMemoryEntry.id)
        ).scalars()
    )
    if not entries:
        raise HTTPException(status_code=404, detail="No coach memory yet")

    row = db.execute(
        select(CoachMemory).where(
            CoachMemory.account_id == aid,
            CoachMemory.context == context,
        )
    ).scalar_one_or_none()

    return CoachMemoryOut(
        digest_md="\n".join(f"- {e.text}" for e in entries),
        entries=_entries_out(db, aid, entries),
        # The container row can legitimately be absent for the '_core' layer,
        # which has entries but no per-context container of its own — so the
        # count comes from the union of the entries' own sources (2026-09-06;
        # it used to read 0 for `_core`, the card most users see first).
        updated_at=row.updated_at if row else max(e.updated_at for e in entries),
        source_session_count=max(
            len((row.entry_source_session_ids or []) if row else []),
            len({str(sid) for e in entries for sid in (e.source_session_ids or [])}),
        ),
        context=context,
    )


def _entries_out(
    db: Session, aid: UUID, entries: list[CoachMemoryEntry]
) -> list[CoachMemoryEntryOut]:
    """Hydrate source sessions in ONE query over the union of ids. Sessions
    retention has deleted (services/retention.py) simply do not resolve."""
    wanted: set[UUID] = set()
    for e in entries:
        for sid in e.source_session_ids or []:
            try:
                wanted.add(UUID(str(sid)))
            except ValueError:
                continue
    sessions: dict[UUID, CoachSession] = {}
    if wanted:
        rows = db.execute(
            select(CoachSession).where(
                CoachSession.account_id == aid, CoachSession.id.in_(list(wanted))
            )
        ).scalars()
        sessions = {cs.id: cs for cs in rows}
    out: list[CoachMemoryEntryOut] = []
    for e in entries:
        found: list[CoachMemorySourceOut] = []
        for sid in e.source_session_ids or []:
            try:
                cs = sessions.get(UUID(str(sid)))
            except ValueError:
                cs = None
            if cs is not None:
                found.append(
                    CoachMemorySourceOut(id=cs.id, title=cs.title, closed_at=cs.updated_at)
                )
        out.append(
            CoachMemoryEntryOut(
                id=e.id,
                text=e.text,
                pinned=e.pinned,
                updated_at=e.updated_at,
                observed_at=e.observed_at,
                valid_until=e.valid_until,
                source_session_count=len(found),
                source_sessions=found,
            )
        )
    return out


# ── Memory UX: edit / pin / forget / add (plan Step 2, 2026-09-06) ──────────
# The user's memory is visible and user-locked on edit: an edited or added
# entry is pinned, and `_plan_operations` already refuses to replace or remove
# a pinned row, so the compactor can never overwrite what the user wrote. No
# ordering change anywhere — `(created_at, id)` stays load-bearing for the
# cached memory block; an edit changes bytes once, which is a legitimate
# invalidation. Budget is enforced (422) so a user edit can never push a layer
# over the limit the compactor guarantees.

_MEMORY_FULL_DETAIL = (
    "Memory for this context is full — shorten this entry or forget another one."
)


class MemoryEntryPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=400)
    pinned: bool | None = None


class MemoryEntryCreate(BaseModel):
    context: str
    text: str = Field(min_length=1, max_length=400)


def _memory_entry_for(db: Session, entry_id: UUID, aid: UUID) -> CoachMemoryEntry:
    e = db.get(CoachMemoryEntry, entry_id)
    if not e or e.account_id != aid:
        raise HTTPException(status_code=404, detail="Memory entry not found")
    return e


def _touch_memory_container(db: Session, aid: UUID, context: str) -> None:
    row = db.execute(
        select(CoachMemory).where(
            CoachMemory.account_id == aid, CoachMemory.context == context
        )
    ).scalar_one_or_none()
    if row is not None:  # absent for `_core`, which has entries but no container
        row.updated_at = datetime.now(UTC)


def _flag_memory_text(db: Session, aid: UUID, endpoint: str, text: str) -> None:
    matched = injection_filter.scan(text)
    if matched:
        injection_filter.flag(db, aid, endpoint, "text", text, matched)


@router.patch("/memory/entries/{entry_id}", response_model=CoachMemoryEntryOut)
def update_memory_entry(
    entry_id: UUID,
    body: MemoryEntryPatch,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> CoachMemoryEntryOut:
    _require_coach_consent(account)
    aid = account.id
    e = _memory_entry_for(db, entry_id, aid)
    text = body.text.strip() if body.text is not None else None
    if text == "":
        raise HTTPException(status_code=422, detail="Memory text cannot be empty")
    edited = text is not None and text != e.text
    if edited:
        layer_entries = list(
            db.execute(
                select(CoachMemoryEntry).where(
                    CoachMemoryEntry.account_id == aid,
                    CoachMemoryEntry.context == e.context,
                )
            ).scalars()
        )
        if not edit_fits_budget(layer_entries, e.context, replace_id=e.id, new_text=text):
            raise HTTPException(status_code=422, detail=_MEMORY_FULL_DETAIL)
        e.text = text
        # A text edit auto-pins: the line is the user's now, and the compactor
        # must never overwrite it (mirrors `_plan_operations`).
        e.pinned = True
        # The user just confirmed it in their own words (migration 0225): date
        # it today, and drop any compactor end date that was about old text.
        e.observed_at = datetime.now(UTC).date()
        e.valid_until = None
    pinned_changed = body.pinned is not None and body.pinned != e.pinned and not edited
    if body.pinned is not None and not edited:
        e.pinned = body.pinned
    if edited or pinned_changed:
        e.updated_at = datetime.now(UTC)
        _touch_memory_container(db, aid, e.context)
    db.commit()
    db.refresh(e)
    if edited and text:
        _flag_memory_text(db, aid, "PATCH /coach/memory/entries/{id}", text)
    from app.services.analytics import track

    layer = "core" if e.context == _CORE_CONTEXT else "context"
    if edited:
        track(
            "coach_memory_entry_edited",
            account_id=aid,
            properties={"context": e.context, "layer": layer},
        )
    elif pinned_changed:
        track(
            "coach_memory_entry_pinned" if e.pinned else "coach_memory_entry_unpinned",
            account_id=aid,
            properties={"context": e.context, "layer": layer},
        )
    return _entries_out(db, aid, [e])[0]


@router.delete("/memory/entries/{entry_id}", status_code=204)
def forget_memory_entry(
    entry_id: UUID,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    """Forget: a hard delete. The user owns the line; there is no soft state
    to keep, and the compactor cannot resurrect it (it only sees current
    entries)."""
    _require_coach_consent(account)
    aid = account.id
    e = _memory_entry_for(db, entry_id, aid)
    context = e.context
    db.delete(e)
    _touch_memory_container(db, aid, context)
    db.commit()
    from app.services.analytics import track

    track(
        "coach_memory_entry_forgotten",
        account_id=aid,
        properties={"context": context, "layer": "core" if context == _CORE_CONTEXT else "context"},
    )
    return Response(status_code=204)


@router.post("/memory/entries", response_model=CoachMemoryEntryOut, status_code=201)
def add_memory_entry(
    body: MemoryEntryCreate,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> CoachMemoryEntryOut:
    """"Tell the coach something to remember." User-authored, pinned,
    no source sessions. `_core` is allowed here (identity-level facts are
    exactly what the user wants the coach to carry everywhere) even though
    session routes never accept it as a context."""
    _require_coach_consent(account)
    aid = account.id
    if body.context != _CORE_CONTEXT and body.context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {body.context}")
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Memory text cannot be empty")
    layer_entries = list(
        db.execute(
            select(CoachMemoryEntry).where(
                CoachMemoryEntry.account_id == aid,
                CoachMemoryEntry.context == body.context,
            )
        ).scalars()
    )
    if not edit_fits_budget(layer_entries, body.context, add_text=text):
        raise HTTPException(status_code=422, detail=_MEMORY_FULL_DETAIL)
    e = CoachMemoryEntry(
        account_id=aid,
        context=body.context,
        text=text,
        pinned=True,
        source_session_ids=[],
        observed_at=datetime.now(UTC).date(),
    )
    db.add(e)
    _touch_memory_container(db, aid, body.context)
    db.commit()
    db.refresh(e)
    _flag_memory_text(db, aid, "POST /coach/memory/entries", text)
    from app.services.analytics import track

    track(
        "coach_memory_entry_added",
        account_id=aid,
        properties={
            "context": body.context,
            "layer": "core" if body.context == _CORE_CONTEXT else "context",
        },
    )
    return _entries_out(db, aid, [e])[0]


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
    # a second fetch per proposal. Each proposal type populates a different
    # subset; the frontend card variant decides which to render based on
    # target_table.
    role_title: str | None = None
    role_company: str | None = None
    achievement_title: str | None = None
    positioning_excerpt: str | None = None

    model_config = {"from_attributes": True}


def _achievement_title_from_proposal(p: CoachExtractionProposal) -> str | None:
    """Extract the title from the achievement JSON payload — for `add` it's
    in proposed_value, for `remove` it's in previous_value (the row may have
    been deleted by another path), for `refine` we prefer the new title in
    proposed_value falling back to previous."""
    for raw in (p.proposed_value, p.previous_value):
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue
        title = data.get("title") if isinstance(data, dict) else None
        if isinstance(title, str) and title.strip():
            return title.strip()[:80]
    return None


def _positioning_excerpt(p: CoachExtractionProposal) -> str | None:
    """First 60 chars of the most-relevant text on the proposal — what
    we'll show on the card so the user knows which paragraph this targets
    without rendering the full text twice."""
    source = p.proposed_value or p.previous_value
    if not source:
        return None
    cleaned = source.strip().replace("\n", " ")
    return cleaned[:60] + ("…" if len(cleaned) > 60 else "")


def _proposal_to_out(
    p: CoachExtractionProposal,
    *,
    role: CareerRole | None = None,
) -> ProposalOut:
    achievement_title = (
        _achievement_title_from_proposal(p) if p.target_table == "achievements" else None
    )
    positioning_excerpt = (
        _positioning_excerpt(p) if p.target_table == "positioning_docs" else None
    )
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
        achievement_title=achievement_title,
        positioning_excerpt=positioning_excerpt,
    )


def _hydrate(db: Session, proposals: list[CoachExtractionProposal]) -> list[ProposalOut]:
    """Batch-load any related rows the cards need so the review UI does
    one fetch, not one per proposal. Today only role proposals need a
    related-row lookup; achievement title is parsed from the proposal
    JSON itself (see _achievement_title_from_proposal) and positioning
    excerpt is parsed from previous/proposed_value directly."""
    role_ids = {p.target_id for p in proposals if p.target_table == "career_roles"}
    roles_by_id: dict[UUID, CareerRole] = {}
    if role_ids:
        rows = db.execute(
            select(CareerRole).where(
                CareerRole.id.in_(role_ids),
                CareerRole.account_id.in_({p.account_id for p in proposals}),
            )
        ).scalars().all()
        roles_by_id = {r.id: r for r in rows}
    return [_proposal_to_out(p, role=roles_by_id.get(p.target_id)) for p in proposals]


@router.post(
    "/sessions/{session_id}/messages/{message_idx}/save-insight",
    response_model=ProposalOut,
)
def save_insight(
    session_id: UUID,
    message_idx: int,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> ProposalOut:
    """Inline "save this insight" action — creates a pending
    `CoachExtractionProposal` row directly from a single user turn,
    without invoking the extractor. The proposal targets the achievement
    library (intent='add') and surfaces in the existing
    CoachProposalsReview queue alongside extractor-generated proposals.

    Scoped to USER turns only — saving the assistant's own paraphrase
    would mix LLM-generated text into the achievement library, which is
    meant to be the user's own words. The frontend only renders the
    bookmark on user messages; this check is the server-side mirror.

    Idempotent — repeated calls for the same (session, message_idx)
    return the existing pending proposal rather than creating a
    duplicate. Enforced at the DB layer by the partial UNIQUE index
    `uq_coach_extraction_user_saved_pending` (migration 0064) plus a
    pre-INSERT lookup to avoid the IntegrityError round-trip on the
    common case (rapid double-click). The DB index is the correctness
    backstop; the lookup is the latency optimisation.
    """
    session = db.get(CoachSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.account_id != aid:
        raise HTTPException(status_code=404, detail="Session not found")

    messages = session.messages or []
    if not 0 <= message_idx < len(messages):
        raise HTTPException(status_code=404, detail="Message index out of range")
    msg = messages[message_idx]
    if not isinstance(msg, dict) or msg.get("role") != "user":
        raise HTTPException(
            status_code=422,
            detail="Only user turns can be saved as insights",
        )
    content = msg.get("content")
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(status_code=422, detail="Message has no content to save")

    # Idempotency lookup: if a pending user-saved insight already
    # exists for this (session, message_idx, achievements) fingerprint,
    # return it instead of creating a duplicate. The partial UNIQUE
    # index from migration 0064 enforces this at the DB layer; the
    # lookup avoids the IntegrityError round-trip on the common
    # rapid-double-click case.
    existing = db.execute(
        select(CoachExtractionProposal).where(
            CoachExtractionProposal.coach_session_id == session_id,
            CoachExtractionProposal.source_message_index == message_idx,
            CoachExtractionProposal.target_table == "achievements",
            CoachExtractionProposal.status == "pending",
            CoachExtractionProposal.source == "user_saved",
        )
    ).scalar_one_or_none()
    if existing is not None:
        return _proposal_to_out(existing)

    # Achievement payload mirrors what the extractor emits for an 'add'
    # (see coach_extractor._validate_achievement_json): title + context
    # fields. Seed `context` with the full user turn so the achievement
    # library captures it verbatim, and derive a short `title` from the
    # first sentence / first 80 chars for the card.
    cleaned = content.strip()
    title_seed = cleaned.split("\n", 1)[0].split(". ", 1)[0].strip()[:80] or cleaned[:80]
    payload = json.dumps(
        {
            "title": title_seed,
            "context": cleaned,
            "metric": None,
            "skills": [],
            "role_id": None,
        }
    )

    # target_id is NOT NULL but unused by _apply_achievement on
    # intent='add' (a fresh uuid4 is minted at accept time). Use a
    # throwaway UUID rather than _PLACEHOLDER_UUID — the placeholder
    # belongs to the positioning lazy-create path which has different
    # semantics; don't conflate the two surfaces.
    proposal = CoachExtractionProposal(
        id=uuid4(),
        account_id=aid,
        coach_session_id=session_id,
        target_table="achievements",
        target_id=uuid4(),
        field="achievement",
        intent="add",
        target_index=None,
        proposed_value=payload,
        previous_value=None,
        source_message_index=message_idx,
        rationale="User-saved insight from coach turn.",
        status="pending",
        source="user_saved",
        soft_suggestion=False,
    )
    db.add(proposal)
    try:
        db.commit()
    except IntegrityError:
        # Backstop for the race that the pre-INSERT lookup can't
        # close: two concurrent saves slipping past the SELECT before
        # either INSERT lands. The partial UNIQUE index from 0064
        # forces one to fail; recover by returning the row that won.
        db.rollback()
        winner = db.execute(
            select(CoachExtractionProposal).where(
                CoachExtractionProposal.coach_session_id == session_id,
                CoachExtractionProposal.source_message_index == message_idx,
                CoachExtractionProposal.target_table == "achievements",
                CoachExtractionProposal.status == "pending",
                CoachExtractionProposal.source == "user_saved",
            )
        ).scalar_one()
        return _proposal_to_out(winner)
    db.refresh(proposal)
    return _proposal_to_out(proposal)


def _pending_proposals(db: Session, session_id: UUID) -> list[ProposalOut]:
    """The session's still-pending proposals, newest first. Both extractor
    and user_saved sources surface in the review queue."""
    existing = db.execute(
        select(CoachExtractionProposal)
        .where(
            CoachExtractionProposal.coach_session_id == session_id,
            CoachExtractionProposal.status == "pending",
        )
        .order_by(CoachExtractionProposal.created_at.desc())
    ).scalars().all()
    return _hydrate(db, list(existing))


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _extracted_since_last_change(db: Session, session: CoachSession) -> bool:
    """True when an extractor run already produced proposals after the
    session last changed (`updated_at` moves on every message). A run that
    produced nothing leaves no row and so is not remembered — the rate limit
    is what bounds those."""
    latest = db.execute(
        select(CoachExtractionProposal.created_at)
        .where(
            CoachExtractionProposal.coach_session_id == session.id,
            CoachExtractionProposal.source == "extractor",
        )
        .order_by(CoachExtractionProposal.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if latest is None or session.updated_at is None:
        return False
    return _as_utc(latest) >= _as_utc(session.updated_at)


@router.post("/sessions/{session_id}/extract", response_model=list[ProposalOut])
def extract_proposals(
    session_id: UUID,
    aid: UUID = Depends(current_account_id),
    account: Account = Depends(account_in_good_standing),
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
        raise HTTPException(status_code=404, detail="Session not found")

    # Offer-decision and negotiation sessions don't extract: there are no
    # field-level edits to apply (achievements/positioning/role bullets are
    # not the artefact of an offer-comparison or salary-negotiation
    # conversation). Early-return [] so the frontend's drawer-close trigger
    # silently no-ops.
    if session.context in ("offer_decision", "negotiation", "role_fit"):
        return []

    # Art. 9 gate: the extractor sends the whole transcript to the model, so
    # it is new coach processing like create / message / synthesize. Without
    # this, withdrawing consent stopped the chat but not the extraction.
    _require_coach_consent(account)

    # Nothing new to read: an extraction already ran after the last change to
    # this session. Serve the pending proposals instead of paying for the
    # same transcript again — the drawer-close trigger fires on every close.
    if _extracted_since_last_change(db, session):
        return _pending_proposals(db, session_id)

    # Cost ceiling. Until 2026-11 this endpoint had none: no rate limit, and
    # (the extractor bypasses `call()`) no budget check or usage row either,
    # so a free account could loop it and spend without limit or trace. Its
    # own bucket rather than `heavy_llm`, so the background trigger can never
    # eat the allowance of the chat the user is actually having.
    rate_limit.check(aid)
    rate_limit.check_keyed("coach_extract", str(aid), max_calls=20, window_seconds=3600)

    proposals = run_extractor(db, aid, session_id)

    # If the extractor returned nothing (LLM unhelpful, network blip,
    # conversation too short), preserve any pending proposals from a prior
    # run — silently wiping them on a no-op call would feel like the
    # feature broke. The replace semantics only fire when there is fresh
    # output to replace them with.
    if not proposals:
        # Re-hydrate the still-pending rows so the caller sees the current
        # state, not an empty list. Both extractor + user_saved sources
        # surface in the review queue — the source filter only matters on
        # the sweep below, not on read.
        return _pending_proposals(db, session_id)

    # Replace pending EXTRACTOR proposals from prior runs of this session —
    # if the user closes the drawer twice without new turns we want the
    # latest extraction to win, not duplicate cards. Resolved
    # (accepted/rejected) proposals stay for audit. The `source='extractor'`
    # filter (migration 0064) protects user-saved insights from being
    # silently destroyed by the sweep — those have a different lifecycle
    # (created on demand, never auto-replaced) and survive re-extraction.
    db.execute(
        delete(CoachExtractionProposal).where(
            CoachExtractionProposal.coach_session_id == session_id,
            CoachExtractionProposal.status == "pending",
            CoachExtractionProposal.source == "extractor",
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


# ── Commitments (migration 0201, plan Step 1) ────────────────────────────────


class CommitmentOut(BaseModel):
    id: UUID
    context: str
    next_step: str
    due: str | None
    obstacle: str | None
    accountability: str | None
    status: str
    review_kind: str | None
    review_note: str | None
    created_at: datetime
    resolved_at: datetime | None


class CommitmentReviewIn(BaseModel):
    kind: Literal["done", "partial", "dropped"]
    note: str | None = Field(default=None, max_length=200)


def _commitment_to_out(c: CoachCommitment) -> CommitmentOut:
    return CommitmentOut(
        id=c.id,
        context=c.context,
        next_step=c.next_step,
        due=c.due,
        obstacle=c.obstacle,
        accountability=c.accountability,
        status=c.status,
        review_kind=c.review_kind,
        review_note=c.review_note,
        created_at=c.created_at,
        resolved_at=c.resolved_at,
    )


@router.get("/commitments", response_model=list[CommitmentOut])
def list_commitments(
    aid: UUID = Depends(current_account_id),
    status: str = "open",
    db: Session = Depends(get_db),
) -> list[CommitmentOut]:
    """Cross-context list of the account's commitments, newest first.
    Filters account + status only — `ix_coach_commitments_account_context_status`
    is account-leftmost, so it covers this. Reads are not consent-gated
    (Art. 15: withdrawal is not erasure)."""
    if status not in {"open", "superseded", "reviewed"}:
        raise HTTPException(status_code=422, detail=f"Unknown status: {status}")
    rows = db.execute(
        select(CoachCommitment)
        .where(CoachCommitment.account_id == aid, CoachCommitment.status == status)
        .order_by(CoachCommitment.created_at.desc())
    ).scalars().all()
    return [_commitment_to_out(c) for c in rows]


@router.post("/commitments/{commitment_id}/review", response_model=CommitmentOut)
def review_commitment(
    commitment_id: UUID,
    body: CommitmentReviewIn,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> CommitmentOut:
    """The Home check-in: "last time you said you'd … — how did it go?"
    answered one screen earlier than the coach would ask. Sets
    status='reviewed' so `_commitment_block` stops injecting it; the coach
    prompt is untouched (v13's "you don't manage the lifecycle" stays true).
    Idempotent on an already-reviewed row. Consent-gated because the answer
    is written to feed a coach context block (Step 4)."""
    _require_coach_consent(account)
    aid = account.id
    c = db.get(CoachCommitment, commitment_id)
    if not c or c.account_id != aid:
        raise HTTPException(status_code=404, detail="Commitment not found")
    if c.status == "reviewed":
        return _commitment_to_out(c)
    if c.status != "open":
        raise HTTPException(status_code=409, detail=f"Commitment is {c.status}, not open")
    note = (body.note or "").strip() or None
    c.status = "reviewed"
    c.resolved_at = datetime.now(UTC)
    c.review_kind = body.kind
    c.review_note = note
    db.commit()
    db.refresh(c)
    if note:
        matched = injection_filter.scan(note)
        if matched:
            injection_filter.flag(
                db, aid, "POST /coach/commitments/{id}/review", "note", note, matched
            )
    from app.services.analytics import track

    track(
        "coach_commitment_reviewed",
        account_id=aid,
        properties={"context": c.context, "kind": body.kind, "has_note": note is not None},
    )
    return _commitment_to_out(c)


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
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> ProposalOut:
    """Apply a pending proposal to the relevant target table.
    Dispatches by ``target_table`` to one of three private helpers.
    Each helper bumps the target row's ``user_edited_at`` (the cooldown
    semantics are symmetric — accepting a proposal counts as "the user
    just touched this field" and prevents the next conversation from
    immediately proposing changes to it again)."""
    aid = account.id
    p = db.get(CoachExtractionProposal, proposal_id)
    if not p or p.account_id != aid:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p.status != "pending":
        raise HTTPException(status_code=409, detail=f"Proposal is {p.status}, not pending")

    role: CareerRole | None = None
    if p.target_table == "career_roles" and p.field == "summary_bullets":
        role = _apply_role_bullet(db, p, aid)
    elif p.target_table == "achievements" and p.field == "achievement":
        _apply_achievement(db, p, aid)
    elif p.target_table == "positioning_docs" and p.field == "content_md":
        _apply_positioning_paragraph(db, p, aid)
    elif p.target_table == "master_cvs" and p.field == "configuration":
        _apply_master_cv_config(db, p, aid)
    elif p.target_table == "jobs" and p.field == "job":
        # Point the card at the job it created, so the UI can link to it.
        p.target_id = coach_capture.apply_job(db, p, account)
    elif p.target_table == "jobs" and p.field == "outcome":
        coach_capture.apply_outcome(db, p, aid)
    elif p.target_table == "credentials" and p.field == "credential":
        coach_capture.apply_credential(db, p, aid)
    elif p.target_table == "external_test_results" and p.field == "test_result":
        coach_capture.apply_test_result(db, p, aid)
    elif p.target_table == "user_notes" and p.field == "note":
        coach_capture.apply_note(db, p, aid)
    elif p.target_table == coach_tidy.TARGET:
        coach_tidy.apply(db, p, aid)
    else:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot apply target_table={p.target_table} field={p.field}",
        )

    # Ordering note (verified after the af5219c postmortem): the apply
    # helpers each call sync_*_doc, which commits internally. SQLAlchemy
    # autoflush ensures the helper's mutation is flushed to the DB before
    # the SELECT inside sync_* runs, so the regenerated content_md
    # reflects post-mutation state — including for the achievement
    # delete path (autoflush issues the DELETE before sync re-reads).
    # The outer commit below is a no-op for the data the helper already
    # committed and only persists the proposal status update.
    p.status = "accepted"
    p.resolved_at = datetime.now(UTC)
    db.commit()
    db.refresh(p)
    return _proposal_to_out(p, role=role)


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
    p.resolved_at = datetime.now(UTC)
    if p.target_table == coach_tidy.TARGET:
        # "Keep it" on a tidy card is housekeeping, not a career signal.
        coach_tidy.on_reject(db, p, aid)
    else:
        # Cross-tab learning: a dismissed suggestion says what NOT to propose.
        profile_signals.record(
            db,
            aid,
            source="coach",
            source_id=p.id,
            kind="proposal_dismissed",
            payload={
                "target": p.target_table,
                "field": p.field,
                "intent": p.intent,
                "proposed": profile_signals.clip(p.proposed_value),
                "rationale": profile_signals.clip(p.rationale, 300),
            },
        )
    db.commit()
    db.refresh(p)
    role = db.get(CareerRole, p.target_id) if p.target_table == "career_roles" else None
    if role is not None and role.account_id != aid:
        role = None
    return _proposal_to_out(p, role=role)
