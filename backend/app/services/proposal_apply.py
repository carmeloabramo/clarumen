"""Accept-side appliers for coach extraction proposals (one per target
surface).

Extracted verbatim from `app/api/coach.py` (improvement report P1-15,
Batch 5). The route (`accept_proposal`) keeps the dispatch + proposal
status update; this module owns the per-surface mutations. The old
deferred `from app.api.strategy import _validate_cv_configuration`
inside `_apply_master_cv_config` is gone — the validator lives in
`services/strategy_utils.py` and is imported at module top.

Raises HTTPException directly (410 gone-target / 422 bad-payload) —
same services-layer convention as `coach_library.py`; the status codes
are part of the accept endpoint's contract.

Commit contract (uneven by design — documented per the 2026-06-10
postmortem lesson):
- `_apply_role_bullet` / `_apply_achievement` end in `sync_*_doc`, which
  commits internally (autoflush pushes the mutation first — see the
  ordering note at the call site in `api/coach.py`).
- `_apply_master_cv_config` commits + refreshes itself, matching that
  convention.
- `_apply_positioning_paragraph` does NOT commit — the caller's outer
  commit persists it.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.coach_extraction import CoachExtractionProposal
from app.models.strategy import MasterCV, PositioningDoc
from app.services.career_render import sync_achievement_doc, sync_career_base_doc
from app.services.strategy_utils import _validate_cv_configuration

_PARAGRAPH_SEP_REGEX = r"\n\s*\n"
_PLACEHOLDER_UUID = UUID("00000000-0000-0000-0000-000000000000")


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
    positioning for the first time via coach (target_id == placeholder).

    Does not commit — the caller's outer commit persists the mutation."""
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

    Validates the configuration via strategy_utils'
    _validate_cv_configuration helper before mutating, returning 422
    on any ownership / linkage violation."""
    if not p.proposed_value:
        raise HTTPException(status_code=410, detail="Proposed configuration missing")

    cv = db.get(MasterCV, p.target_id)
    if cv is None or cv.account_id != aid:
        raise HTTPException(status_code=410, detail="Target master CV slot no longer exists")

    try:
        payload = json.loads(p.proposed_value)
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
