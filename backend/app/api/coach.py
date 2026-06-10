import json
import logging
import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents import LLM_USER_FACING_ERROR, BudgetExceeded, LLMError, topic_classifier
from app.agents import coach as coach_agent
from app.agents.coach_extractor import extract_proposals as run_extractor
from app.agents.coach_memory import compact_coach_memory
from app.api.deps import current_account_id, require_active_subscription
from app.db import get_db
from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.coach_extraction import CoachExtractionProposal
from app.models.coach_memory import CoachMemory
from app.models.coach_session import CoachSession
from app.models.strategy import AchievementDoc, MasterCV, PositioningDoc
from app.services import injection_filter, rate_limit
from app.services.agent_refusals import log_refusal
from app.services.career_render import sync_achievement_doc, sync_career_base_doc
from app.services.coach_config import get_coach_config
from app.services.seed import CV_SLOTS

log = logging.getLogger(__name__)

_PARAGRAPH_SEP_REGEX = r"\n\s*\n"
_PLACEHOLDER_UUID = UUID("00000000-0000-0000-0000-000000000000")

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
}

router = APIRouter(prefix="/coach", tags=["coach"])


# API-level allowlist of contexts with a complete implementation chain
# (prompt template + synthesis dispatch + frontend renderer). The DB
# CHECK in migration 0045 is forward-looking; the API stays pinned to
# fully-shipped contexts. Phase 2 (promotion) added here atomically with
# its addendum + synthesis + /grow-here entry point + frontend renderer
# in migration 0047. Negotiation (B22) added with migration 0104 + the
# /negotiate-salary entry point. The DB is the floor; the API is the contract.
_ALLOWED_CONTEXTS = {"coach", "career_base", "offer_decision", "promotion", "negotiation"}
# Synthesis kinds the latest-closed-synthesis endpoint will surface.
# Mirrors the values written by /sessions/{id}/synthesize via the
# context→kind fallback table. Same allowlist discipline as
# _ALLOWED_CONTEXTS — keeps the GET filter from being an open string.
_ALLOWED_SYNTHESIS_KINDS = {"directions", "offer_decision", "promotion", "negotiation"}


class LatestSynthesisOut(BaseModel):
    """Response shape for GET /coach/sessions/latest-closed-synthesis.
    Mirrors the TypeScript `LatestSynthesisResponse` in
    `frontend/src/types.ts`. `synthesis` is the raw JSONB blob and
    varies per kind (directions / offer_decision / promotion)."""

    session_id: UUID
    synthesis_kind: str
    synthesis: dict
    closed_at: datetime | None


class CoachSessionOut(BaseModel):
    id: UUID
    phase: str
    focus_notes: str
    messages: list
    synthesis: dict | None
    synthesis_kind: str | None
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


@router.post("/sessions", response_model=CoachSessionOut)
def create_session(
    body: StartSessionIn,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CoachSession:
    if body.context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {body.context}")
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
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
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
    session = _get_open_session(db, session_id, aid)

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

    # Layer 2: topic classifier — block off-topic messages before invoking Opus.
    # Pass the prior assistant turn (if any) so the classifier can judge short
    # user replies in context. Without it, "building and learning" reads as
    # an ambiguous fragment; with the coach's preceding "What energizes you?"
    # it's an obvious career answer. See migration 0134 + the 2026-05-31 ADR
    # on the conversational-continuation rule.
    prior_assistant_turn: str | None = None
    for m in reversed(list(session.messages)):
        if isinstance(m, dict) and m.get("role") == "assistant":
            content = m.get("content")
            if isinstance(content, str) and content.strip():
                prior_assistant_turn = content
                break
    verdict = topic_classifier.classify(
        body.content, db=db, prior_assistant_turn=prior_assistant_turn
    )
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
    user_content = body.content
    session_context = session.context
    session_tone = session.tone
    final_session_id = session.id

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
                meta=stream_meta,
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
            persisted.append({
                "role": "assistant",
                "content": assistant_text,
                "stage": final_stage,
            })
            fresh.messages = persisted
            fresh.updated_at = datetime.now(UTC)
            db.commit()

            from app.services.analytics import track
            track(
                "coach_message_sent",
                account_id=aid,
                properties={"turn_count_after": len(persisted) // 2},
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
            })

        except BudgetExceeded as e:
            log_refusal(db, aid, "coach", user_content, "budget_exceeded")
            yield _sse_event("error", {
                "code": "budget_exceeded",
                "scope": e.scope,
                "message": str(e),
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
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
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
    session = _get_open_session(db, session_id, aid)

    # Same per-account hour cap as send_message — synthesize is the most
    # expensive call in the product (Opus, thinking, 16k max_tokens) and
    # shares the heavy_llm bucket so a user can't loop either endpoint
    # independently. After the session existence check so 404 fires first.
    rate_limit.check_keyed("heavy_llm", str(aid), max_calls=30, window_seconds=3600)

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

            # Translate insufficient_depth into a structured SSE error
            # frame. The frontend's coachErrors.ts handles the code.
            if isinstance(result, dict) and result.get("error") == "insufficient_depth":
                yield _sse_event("error", {
                    "code": "insufficient_depth",
                    "message": _build_depth_message(result, session_context, final_session_id),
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
            log_refusal(db, aid, "coach", "<synthesize>", "budget_exceeded")
            yield _sse_event("error", {
                "code": "budget_exceeded",
                "scope": e.scope,
                "message": str(e),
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
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    session = _get_open_session(db, session_id, aid)
    session.status = "closed"
    session.updated_at = datetime.now(UTC)
    db.commit()
    # `db.refresh` is **best-effort, not a concurrency guarantee**. It
    # re-reads the row so any committed `/synthesize` write that landed
    # before this point flows into the compactor. But a `/synthesize`
    # commit that races *between* this refresh and the compaction read
    # (or a `/message` stream that commits its final `messages` append
    # after our refresh but before we run) will be missed by the first
    # compaction. No data loss: the next time the user closes a session
    # in this context the compactor picks up the prior session's
    # synthesis via the source_session_ids replay. We deliberately do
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
    # The next session close retries from a clean prior digest.
    try:
        compact_coach_memory(db, aid, session.context, session)
    except Exception:
        log.exception("coach memory compaction failed for session %s", session_id)
    return {"ok": True}


class SaveToLibraryIn(BaseModel):
    """Drafts as reviewed/edited on the synthesis screen. `cv_md_by_slot`
    is keyed by direction slot (slot_1..slot_3); missing keys fall back to
    the stored synthesis `cv_md` for that direction."""

    cv_md_by_slot: dict[str, str] = Field(default_factory=dict)
    achievements_md: str = ""
    positioning_md: str = ""


def _resolve_direction_role_ids(
    direction: dict,
    owned_role_ids: set[UUID],
    all_role_ids: list[UUID],
) -> tuple[list[UUID], int, bool]:
    """Resolve a synthesis direction's emitted `role_ids` (prompt v4,
    migration 0137) against the account's actual career_roles.

    LLM-echoed ids are untrusted input: non-UUID strings and ids that do
    not belong to the account are dropped. When nothing survives — pre-v4
    synthesis with no `role_ids` key, a garbled emission, or an all-foreign
    list — fall back to ALL account roles so the slot's recompose
    configuration is never empty under a coach-written CV (an empty config
    would re-create the "no roles selected" state this endpoint exists to
    fix, and a Recompose from it would destroy the CV).

    Returns ``(resolved_ids, dropped_count, used_fallback)``.
    ``used_fallback`` is True on the all-roles path — the caller persists it
    as ``config_source='coach_fallback'`` (migration 0138) so the UI can
    tell the user the selection was a default, not a coach choice.
    """
    raw = direction.get("role_ids")
    resolved: list[UUID] = []
    seen: set[UUID] = set()
    dropped = 0
    if isinstance(raw, list):
        for item in raw:
            try:
                candidate = UUID(str(item))
            except (TypeError, ValueError):
                dropped += 1
                continue
            if candidate not in owned_role_ids:
                dropped += 1
                continue
            if candidate in seen:
                continue
            resolved.append(candidate)
            seen.add(candidate)
    if not resolved:
        return list(all_role_ids), dropped, True
    return resolved, dropped, False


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
    endpoints this replaces.
    """
    session = _get_open_session(db, session_id, aid)
    if session.status != "open":
        raise HTTPException(status_code=409, detail="Session is already closed")
    if session.phase != "synthesis" or not isinstance(session.synthesis, dict):
        raise HTTPException(status_code=422, detail="Session has no synthesis to save")
    kind = session.synthesis_kind or _SYNTHESIS_KIND_FALLBACK.get(session.context, "directions")
    if kind != "directions":
        raise HTTPException(
            status_code=422,
            detail="Only direction syntheses can be saved to the strategy library",
        )
    directions = session.synthesis.get("directions")
    if not isinstance(directions, list) or not directions:
        raise HTTPException(status_code=422, detail="Synthesis contains no directions")

    now = datetime.now(UTC)
    all_role_ids = list(
        db.execute(select(CareerRole.id).where(CareerRole.account_id == aid)).scalars().all()
    )
    owned_role_ids = set(all_role_ids)

    slots_saved: list[str] = []
    scan_targets: list[tuple[str, str | None, str | None]] = []
    for direction in directions:
        if not isinstance(direction, dict):
            continue
        slot = direction.get("slot")
        if slot not in CV_SLOTS:
            log.warning("save-to-library: synthesis emitted unknown slot %r — skipped", slot)
            continue
        row = db.execute(
            select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
        ).scalar_one_or_none()
        if row is None:
            # Slots are seeded at signup; absence means a broken account.
            raise HTTPException(status_code=404, detail=f"Master CV slot {slot} not found")

        role_ids, dropped, used_fallback = _resolve_direction_role_ids(
            direction, owned_role_ids, all_role_ids
        )
        if dropped:
            log.warning(
                "save-to-library: dropped %d unresolvable role_id(s) for %s "
                "(session %s); %d kept",
                dropped, slot, session_id, len(role_ids),
            )

        title = direction.get("title")
        content_md = body.cv_md_by_slot.get(slot) or direction.get("cv_md") or ""
        target_audience = direction.get("target_audience")

        if title:
            row.title = str(title)[:200]
        row.content_md = content_md
        row.role_ids = role_ids
        # Clear manual-config leftovers: the coach CV supersedes whatever
        # per-slot configuration existed before this session. The account
        # positioning doc is rewritten by this same save, so a stale
        # per-slot override would silently skew the next Recompose.
        row.achievement_ids_by_role = {}
        row.positioning_override = None
        # 500 is the column cap (matches MasterCVUpdate's max_length), NOT
        # the prompt's <=120-char guidance — deliberate: an over-long LLM
        # emission is stored verbatim rather than mid-sentence-truncated,
        # and recompose reads it back unchanged either way (2026-06-05
        # review follow-up: divergence is intentional, not drift).
        row.target_audience = str(target_audience)[:500] if target_audience else None
        # Provenance for the Strategy Library UI (migration 0138): banner
        # ("built by your coach") when non-NULL, plus an "all roles by
        # default" badge on the fallback value. Cleared back to NULL by the
        # strategy PUT when the user submits their own role/achievement
        # config.
        row.config_source = "coach_fallback" if used_fallback else "coach"
        # The coach CV counts as a composition: content was just generated
        # from the current strategy data, so the slot is fresh by
        # definition. Without this, the doc writes below instantly trip
        # `_master_cv_is_stale` against a composed_at from a past manual
        # compose (or leave NULL semantics for never-composed slots).
        row.composed_at = now
        slots_saved.append(slot)
        scan_targets.append((slot, content_md, row.title))

    if not slots_saved:
        raise HTTPException(status_code=422, detail="Synthesis contains no saveable slots")

    ach_doc = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == aid)
    ).scalar_one_or_none()
    if ach_doc is None:
        ach_doc = AchievementDoc(account_id=aid, content_md=body.achievements_md, updated_at=now)
        db.add(ach_doc)
    else:
        ach_doc.content_md = body.achievements_md
        ach_doc.updated_at = now

    pos_doc = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == aid)
    ).scalar_one_or_none()
    if pos_doc is None:
        pos_doc = PositioningDoc(
            account_id=aid, content_md=body.positioning_md,
            updated_at=now, user_edited_at=now,
        )
        db.add(pos_doc)
    else:
        pos_doc.content_md = body.positioning_md
        pos_doc.updated_at = now
        # Same semantics as PUT /strategy/positioning: the user reviewed
        # (and possibly hand-edited) this draft before saving, so the
        # extractor's recent-manual-edit cooldown should apply.
        pos_doc.user_edited_at = now

    session.status = "closed"
    session.updated_at = now
    db.commit()

    # Injection-filter audit after commit, mirroring the PUT endpoints
    # this replaces (strategy.py update_master_cv / update_positioning).
    # Per-field scan (2026-06-05 review follow-up): the previous
    # scan_many + attribute-to-content_md-when-truthy heuristic could flag
    # a title-only match with a raw_value (the CV body) that doesn't
    # contain the pattern, sending admin moderation hunting in the wrong
    # field. Scanning each field separately keeps raw == the matched text.
    for slot, content_md, title in scan_targets:
        for field_suffix, text in (("content_md", content_md), ("title", title)):
            if not text:
                continue
            matched = injection_filter.scan(text)
            if matched:
                injection_filter.flag(
                    db, aid, "POST /coach/sessions/save-to-library",
                    f"{slot}.{field_suffix}", text, matched,
                )
    for field_name, text in (
        ("achievements_md", body.achievements_md),
        ("positioning_md", body.positioning_md),
    ):
        matched = injection_filter.scan(text)
        if matched:
            injection_filter.flag(
                db, aid, "POST /coach/sessions/save-to-library", field_name, text, matched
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
    db.refresh(session)
    try:
        compact_coach_memory(db, aid, session.context, session)
    except Exception:
        log.exception("coach memory compaction failed for session %s", session_id)

    return {"ok": True, "slots_saved": slots_saved}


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
        raise HTTPException(status_code=403, detail="Forbidden")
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
        raise HTTPException(status_code=403, detail="Forbidden")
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


class CoachMemoryOut(BaseModel):
    """Response shape for GET /coach/memory. Read-only this ship — no
    edit/forget controls. The deferred 'AI memory UX layer' roadmap
    item adds those when the UX is fleshed out."""

    digest_md: str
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
    has not closed any session in this context yet."""
    if context not in _ALLOWED_CONTEXTS:
        raise HTTPException(status_code=422, detail=f"Unknown context: {context}")
    row = db.execute(
        select(CoachMemory).where(
            CoachMemory.account_id == aid,
            CoachMemory.context == context,
        )
    ).scalar_one_or_none()
    if row is None or not (row.digest_md or "").strip():
        raise HTTPException(status_code=404, detail="No coach memory yet")
    return CoachMemoryOut(
        digest_md=row.digest_md,
        updated_at=row.updated_at,
        source_session_count=len(row.source_session_ids or []),
        context=row.context,
    )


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
            select(CareerRole).where(CareerRole.id.in_(role_ids))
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
    _sub: UUID = Depends(require_active_subscription),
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
        raise HTTPException(status_code=403, detail="Forbidden")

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

    # Offer-decision and negotiation sessions don't extract: there are no
    # field-level edits to apply (achievements/positioning/role bullets are
    # not the artefact of an offer-comparison or salary-negotiation
    # conversation). Early-return [] so the frontend's drawer-close trigger
    # silently no-ops.
    if session.context in ("offer_decision", "negotiation"):
        return []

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
        existing = db.execute(
            select(CoachExtractionProposal)
            .where(
                CoachExtractionProposal.coach_session_id == session_id,
                CoachExtractionProposal.status == "pending",
            )
            .order_by(CoachExtractionProposal.created_at.desc())
        ).scalars().all()
        return _hydrate(db, list(existing))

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
    """Apply a pending proposal to the relevant target table.
    Dispatches by ``target_table`` to one of three private helpers.
    Each helper bumps the target row's ``user_edited_at`` (the cooldown
    semantics are symmetric — accepting a proposal counts as "the user
    just touched this field" and prevents the next conversation from
    immediately proposing changes to it again)."""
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
    db.commit()
    db.refresh(p)
    role = db.get(CareerRole, p.target_id) if p.target_table == "career_roles" else None
    return _proposal_to_out(p, role=role)


# ──────────────────────────────────────────────────────────────────────────
# Accept-side appliers (one per target surface)
# ──────────────────────────────────────────────────────────────────────────


def _apply_role_bullet(db: Session, p: CoachExtractionProposal, aid: UUID) -> CareerRole:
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
    role.user_edited_at = datetime.now(UTC)
    sync_career_base_doc(db, aid)
    return role


def _resolve_achievement_role_id(db: Session, raw_role_id, aid: UUID) -> UUID | None:
    """Resolve and ownership-check a role_id from an achievement payload.
    The extractor's _validate_achievement_json already drops links to
    unknown UUIDs, but that guard only fires at extraction time. A
    manually-crafted or replayed accept request with a valid UUID
    belonging to another account's role would slip through without
    re-checking here. Returns None for missing/invalid input or
    cross-account role IDs."""
    if not raw_role_id:
        return None
    try:
        role_uuid = UUID(str(raw_role_id))
    except (ValueError, AttributeError):
        return None
    role = db.get(CareerRole, role_uuid)
    if not role or role.account_id != aid:
        return None
    return role_uuid


def _apply_achievement(db: Session, p: CoachExtractionProposal, aid: UUID) -> None:
    """Apply an achievement add/refine/remove. Achievement payloads travel
    as JSON in proposed_value (see coach_extractor._validate_achievement_json
    for the schema)."""
    now = datetime.now(UTC)

    if p.intent == "add":
        if not p.proposed_value:
            raise HTTPException(status_code=410, detail="Proposed achievement payload missing")
        try:
            data = json.loads(p.proposed_value)
        except (json.JSONDecodeError, TypeError) as e:
            raise HTTPException(status_code=422, detail=f"Invalid achievement payload: {e}") from e
        item = Achievement(
            id=uuid4(),
            account_id=aid,
            role_id=_resolve_achievement_role_id(db, data.get("role_id"), aid),
            title=data.get("title", ""),
            context=data.get("context"),
            metric=data.get("metric"),
            skills=data.get("skills") or [],
            user_edited_at=now,
        )
        db.add(item)
    else:
        item = db.get(Achievement, p.target_id)
        if not item or item.account_id != aid:
            raise HTTPException(status_code=410, detail="Target achievement no longer exists")

        if p.intent == "refine":
            if not p.proposed_value:
                raise HTTPException(status_code=410, detail="Proposed achievement payload missing")
            try:
                data = json.loads(p.proposed_value)
            except (json.JSONDecodeError, TypeError) as e:
                raise HTTPException(
                    status_code=422, detail=f"Invalid achievement payload: {e}"
                ) from e
            item.title = data.get("title", item.title)
            item.context = data.get("context")
            item.metric = data.get("metric")
            item.skills = data.get("skills") or []
            item.role_id = _resolve_achievement_role_id(db, data.get("role_id"), aid)
            item.user_edited_at = now
        else:  # remove
            db.delete(item)

    sync_achievement_doc(db, aid)


def _apply_positioning_paragraph(db: Session, p: CoachExtractionProposal, aid: UUID) -> None:
    """Apply a positioning add/refine/remove at paragraph granularity.
    Lazy-creates the PositioningDoc row when the user is enriching
    positioning for the first time via coach (target_id == placeholder)."""
    now = datetime.now(UTC)

    doc: PositioningDoc | None
    if p.target_id == _PLACEHOLDER_UUID:
        # First-time positioning via coach: only "add" is meaningful.
        if p.intent != "add" or not p.proposed_value:
            raise HTTPException(
                status_code=410,
                detail="Positioning doc was created elsewhere or proposed value missing",
            )
        existing = db.execute(
            select(PositioningDoc).where(PositioningDoc.account_id == aid)
        ).scalar_one_or_none()
        if existing is not None and (existing.content_md or "").strip():
            # Race: between extract and accept, the user (or another path)
            # created a positioning doc with content. The proposal's
            # implicit precondition was "no doc exists" — silently
            # appending to a doc the user already wrote is a correctness
            # violation (they accepted "your first positioning statement",
            # not "append to your existing one"). 410 with a routing hint.
            raise HTTPException(
                status_code=410,
                detail=(
                    "Positioning doc was created with content elsewhere — "
                    "open /strategy to review and re-do this change there."
                ),
            )
        if existing is not None:
            # Existing doc but empty (rare — user opened the editor and
            # saved blank). Treat the same as no doc: write the new
            # paragraph as the canonical first content.
            existing.content_md = p.proposed_value.strip()
            existing.user_edited_at = now
            return
        doc = PositioningDoc(
            account_id=aid,
            content_md=p.proposed_value.strip(),
            user_edited_at=now,
        )
        db.add(doc)
        return
    else:
        doc = db.get(PositioningDoc, p.target_id)
        if not doc or doc.account_id != aid:
            raise HTTPException(status_code=410, detail="Target positioning doc no longer exists")

    paragraphs = [
        p_.strip() for p_ in re.split(_PARAGRAPH_SEP_REGEX, doc.content_md or "") if p_.strip()
    ]

    if p.intent == "add":
        if not p.proposed_value:
            raise HTTPException(status_code=410, detail="Proposed paragraph missing")
        paragraphs.append(p.proposed_value.strip())
    elif p.intent == "refine":
        if (
            p.target_index is not None
            and 0 <= p.target_index < len(paragraphs)
            and p.proposed_value
        ):
            paragraphs[p.target_index] = p.proposed_value.strip()
        else:
            raise HTTPException(
                status_code=410,
                detail="Target paragraph no longer exists at the proposed index",
            )
    else:  # remove
        if p.target_index is not None and 0 <= p.target_index < len(paragraphs):
            paragraphs.pop(p.target_index)
        else:
            raise HTTPException(
                status_code=410,
                detail="Target paragraph no longer exists at the proposed index",
            )

    doc.content_md = "\n\n".join(paragraphs)
    doc.user_edited_at = now


def _apply_master_cv_config(db: Session, p: CoachExtractionProposal, aid: UUID) -> None:
    """Apply a master_cvs/configuration proposal: overwrite role_ids +
    achievement_ids_by_role on the targeted master_cv row, null
    ``composed_at`` so the existing staleness banner flags the slot.
    The user explicitly recomposes to apply the new configuration to
    ``content_md`` — no auto-recompose (LLM cost + user agency).

    Validates the configuration via the strategy module's
    _validate_cv_configuration helper before mutating, returning 422
    on any ownership / linkage violation."""
    import json as _json

    from app.api.strategy import _validate_cv_configuration

    if not p.proposed_value:
        raise HTTPException(status_code=410, detail="Proposed configuration missing")

    cv = db.get(MasterCV, p.target_id)
    if cv is None or cv.account_id != aid:
        raise HTTPException(status_code=410, detail="Target master CV slot no longer exists")

    try:
        payload = _json.loads(p.proposed_value)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=422, detail=f"Invalid master_cv proposal payload: {exc}"
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="master_cv proposal payload must be an object")

    variant = payload.get("variant")
    if variant != cv.variant:
        raise HTTPException(
            status_code=422,
            detail=f"Proposal variant {variant!r} does not match slot {cv.variant!r}",
        )

    role_ids_raw = payload.get("role_ids") or []
    if not isinstance(role_ids_raw, list):
        raise HTTPException(status_code=422, detail="role_ids must be a list of UUIDs")
    try:
        role_ids = [UUID(str(r)) for r in role_ids_raw]
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=422, detail=f"role_ids contains non-UUID value: {exc}"
        ) from exc

    ach_map_raw = payload.get("achievement_ids_by_role") or {}
    if not isinstance(ach_map_raw, dict):
        raise HTTPException(
            status_code=422,
            detail="achievement_ids_by_role must be an object keyed by role UUID",
        )
    # Coerce inner lists to plain string lists (JSONB persists strings).
    # UUID-validate every key + every value so this branch matches the
    # discipline _clean_master_cv_proposal applies at extraction time.
    # _validate_cv_configuration only checks key membership in role_ids
    # (not key UUID format), so without this pass a malformed string
    # could land in the JSONB column even though it's unreachable today.
    ach_map: dict[str, list[str]] = {}
    for key, lst in ach_map_raw.items():
        if not isinstance(lst, list):
            raise HTTPException(
                status_code=422,
                detail=f"achievement_ids_by_role[{key!r}] must be a list",
            )
        try:
            key_canonical = str(UUID(str(key)))
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=422,
                detail=f"achievement_ids_by_role key {key!r} is not a valid UUID: {exc}",
            ) from exc
        clean_list: list[str] = []
        for v in lst:
            try:
                clean_list.append(str(UUID(str(v))))
            except (ValueError, TypeError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"achievement_ids_by_role[{key_canonical!r}] "
                    f"contains non-UUID value: {exc}",
                ) from exc
        ach_map[key_canonical] = clean_list

    # Validate ownership + linkage. Raises 422 on any violation.
    _validate_cv_configuration(db, aid, role_ids, ach_map)

    cv.role_ids = role_ids
    cv.achievement_ids_by_role = ach_map
    # Staleness: nulling composed_at fires the yellow banner in the CVs
    # tab so the user knows the new configuration needs an explicit
    # Recompose to flow through to content_md.
    cv.composed_at = None
    # Commit immediately so this branch matches the convention every
    # other apply helper follows (via sync_*_doc, which commits
    # internally). The outer accept_proposal will commit again to
    # persist the proposal status update — a cheap no-op for the cv
    # row already written here.
    db.commit()
    db.refresh(cv)
