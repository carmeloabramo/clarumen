"""Atomic save of a coach directions-synthesis into the strategy library.

Extracted verbatim from `app/api/coach.py::save_session_to_library`
(improvement report P1-15, Batch 5): 150+ lines of multi-table mutation
lived in a route handler. The route keeps transport concerns (session
lookup, analytics, memory compaction); this module owns the validation +
mutation + commit + injection audit as one unit.

Raises HTTPException directly — same services-layer convention as
`rate_limit.py` / `quotas.py`; the guards are domain rules whose status
codes are part of the endpoint's contract.

Behavioural invariants (AST-pinned by tests/api/test_coach_save_to_library.py):
- every saved slot gets `composed_at = now` (the same Python `now` the doc
  writes use — clock skew vs the DB clock would instantly re-trip the
  stale banner, 2026-06-05 bug);
- the session is closed in the same commit;
- `role_ids` and `config_source` are written per slot.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.career_role import CareerRole
from app.models.coach_session import CoachSession
from app.models.strategy import AchievementDoc, MasterCV, PositioningDoc
from app.services import injection_filter
from app.services.seed import CV_SLOTS

log = logging.getLogger(__name__)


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


def save_synthesis_to_library(
    db: Session,
    account_id: UUID,
    session: CoachSession,
    *,
    cv_md_by_slot: dict[str, str],
    achievements_md: str,
    positioning_md: str,
    default_kind: str,
) -> tuple[list[str], list[str]]:
    """Validate + persist the synthesis in one transaction; returns
    ``(slots_saved, compose_slots)``: compose_slots are the saved slots left
    without a CV, which the client composes next (coach_synthesis v7). See
    the route docstring in `api/coach.py` for the product history
    (replaces five parallel PUTs, 2026-06-05 bug)."""
    if session.status != "open":
        raise HTTPException(status_code=409, detail="Session is already closed")
    if session.phase != "synthesis" or not isinstance(session.synthesis, dict):
        raise HTTPException(status_code=422, detail="Session has no synthesis to save")
    kind = session.synthesis_kind or default_kind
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
        db.execute(
            select(CareerRole.id).where(CareerRole.account_id == account_id)
        ).scalars().all()
    )
    owned_role_ids = set(all_role_ids)

    slots_saved: list[str] = []
    compose_slots: list[str] = []
    scan_targets: list[tuple[str, str | None, str | None]] = []
    for direction in directions:
        if not isinstance(direction, dict):
            continue
        slot = direction.get("slot")
        if slot not in CV_SLOTS:
            log.warning("save-to-library: synthesis emitted unknown slot %r — skipped", slot)
            continue
        row = db.execute(
            select(MasterCV).where(MasterCV.account_id == account_id, MasterCV.variant == slot)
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
                dropped, slot, session.id, len(role_ids),
            )

        title = direction.get("title")
        # coach_synthesis v7 (0253, PR 15b) no longer writes a CV: the slot is
        # saved empty and `composed_at=None`, and the client then runs the CV
        # composer per slot (POST /strategy/master-cvs/{slot}/compose, free
        # for this first compose of a coach-configured slot). A CV still in
        # the request or in a pre-v7 synthesis is saved as before.
        content_md = (cv_md_by_slot.get(slot) or direction.get("cv_md") or "").strip()
        target_audience = direction.get("target_audience")

        if title:
            row.title = str(title)[:200]
        row.content_md = content_md
        row.role_ids = role_ids
        # Clear manual-config leftovers: the coach CV supersedes whatever
        # per-slot configuration existed before this session. The account
        # positioning doc is rewritten by this same save, so a stale
        # per-slot override would silently skew the next Recompose.
        # Empty ({}) now means "include ALL achievements of the selected
        # roles" — compose_master_cv fills the default per role (cv_composer
        # "empty = all"), so a coach Recompose ships full achievement evidence
        # rather than the old zero-achievements CV.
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
        # A coach CV counts as a composition: content was just generated
        # from the current strategy data, so the slot is fresh by
        # definition. Without this, the doc writes below instantly trip
        # `_master_cv_is_stale` against a composed_at from a past manual
        # compose (or leave NULL semantics for never-composed slots).
        row.composed_at = now if content_md else None
        slots_saved.append(slot)
        if not content_md:
            compose_slots.append(slot)
        scan_targets.append((slot, content_md, row.title))

    if not slots_saved:
        raise HTTPException(status_code=422, detail="Synthesis contains no saveable slots")

    ach_doc = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == account_id)
    ).scalar_one_or_none()
    if ach_doc is None:
        ach_doc = AchievementDoc(account_id=account_id, content_md=achievements_md, updated_at=now)
        db.add(ach_doc)
    else:
        ach_doc.content_md = achievements_md
        ach_doc.updated_at = now

    pos_doc = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == account_id)
    ).scalar_one_or_none()
    if pos_doc is None:
        pos_doc = PositioningDoc(
            account_id=account_id, content_md=positioning_md,
            updated_at=now, user_edited_at=now,
        )
        db.add(pos_doc)
    else:
        pos_doc.content_md = positioning_md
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
                    db, account_id, "POST /coach/sessions/save-to-library",
                    f"{slot}.{field_suffix}", text, matched,
                )
    for field_name, text in (
        ("achievements_md", achievements_md),
        ("positioning_md", positioning_md),
    ):
        matched = injection_filter.scan(text)
        if matched:
            injection_filter.flag(
                db, account_id, "POST /coach/sessions/save-to-library",
                field_name, text, matched,
            )

    return slots_saved, compose_slots
