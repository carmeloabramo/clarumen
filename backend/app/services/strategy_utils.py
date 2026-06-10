"""Master-CV staleness probes + CV-configuration validation.

Extracted verbatim from `app/api/strategy.py` (improvement report P1-15,
Batch 5) so that `services/proposal_apply.py` can validate coach-proposed
CV configurations without an API-module → API-module import (the old
deferred `from app.api.strategy import _validate_cv_configuration` in
`api/coach.py`).

Commit contract: nothing here mutates or commits. The staleness helpers
are read-only; `_validate_cv_configuration` only SELECTs and raises.
`_validate_cv_configuration` raises HTTPException directly — same
services-layer convention as `rate_limit.py` / `coach_library.py`; the
422s are domain rules whose status codes are part of the endpoints'
contracts.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, func, select, union_all
from sqlalchemy.orm import Session

from app.models.achievement import Achievement
from app.models.background import (
    Credential,
    Education,
    Interest,
    Patent,
    Publication,
    Volunteering,
)
from app.models.career_role import CareerRole
from app.models.strategy import CareerBaseDoc, MasterCV, PositioningDoc

# Sentinel distinguishing "caller didn't precompute" from a legitimate
# computed None ("account has no dependency rows at all").
_DEPS_UNSET: object = object()


def _account_deps_stmt(account_id: UUID) -> Select:
    """The eight account-level staleness sources collapsed into one
    statement: MAX over a UNION ALL of two doc-row scalars and six
    background-table MAXes. Exposed separately from the executor so
    `tests/api/test_master_cv_staleness.py` can assert completeness on
    the compiled SQL (the SQLite test DB can't create the PG-UUID
    tables, so a seeded-data test isn't available)."""
    parts = [
        select(PositioningDoc.updated_at.label("ts")).where(
            PositioningDoc.account_id == account_id
        ),
        select(CareerBaseDoc.updated_at.label("ts")).where(
            CareerBaseDoc.account_id == account_id
        ),
    ] + [
        select(func.max(model.updated_at).label("ts")).where(model.account_id == account_id)
        for model in (Education, Credential, Volunteering, Publication, Patent, Interest)
    ]
    deps = union_all(*parts).subquery()
    return select(func.max(deps.c.ts))


def _account_deps_max_updated(db: Session, account_id: UUID) -> datetime | None:
    """Most recent change across the account-level CV dependencies, in one
    round-trip (P1-12 — this is the collapse the old per-slot docstring
    predicted). None when the account has no dependency rows."""
    return db.execute(_account_deps_stmt(account_id)).scalar_one_or_none()


def _master_cv_is_stale(
    db: Session,
    account_id: UUID,
    row: MasterCV,
    *,
    account_deps_max: datetime | None | object = _DEPS_UNSET,
) -> bool:
    """A slot is stale when content_md was composed before the most recent
    change to a row it depends on. Never-composed slots are not stale (the
    user hasn't asked for a banner; they haven't composed yet).

    Dependencies considered:
    - the account-level set, one UNION ALL query via
      `_account_deps_max_updated`: positioning_doc, career_base_doc, and
      MAX(updated_at) over education / credentials / volunteering /
      publications / patents / interests (all six feed `_strategy_context`
      and therefore the composed CV; interests joined the set when
      migration 0131 promoted them to a per-item table).
    - career_roles in `role_ids` (their updated_at) — varies per slot.
    - achievements in `achievement_ids_by_role` (their updated_at) —
      varies per slot.

    Query budget: 1 account-level query + up to 2 per slot. Loop callers
    (`list_master_cvs`, 5 slots) precompute the account-level value once
    and pass it via `account_deps_max`, so the request worst case is ~11
    queries (was ~50 before the 2026-06-10 collapse). Single-row callers
    omit the kwarg and pay the one extra query.
    """
    composed_at = row.composed_at
    if composed_at is None:
        return False

    deps_max = (
        _account_deps_max_updated(db, account_id)
        if account_deps_max is _DEPS_UNSET
        else account_deps_max
    )
    if isinstance(deps_max, datetime) and deps_max > composed_at:
        return True

    role_ids = list(row.role_ids or [])
    if role_ids:
        max_role = db.execute(
            select(func.max(CareerRole.updated_at)).where(CareerRole.id.in_(role_ids))
        ).scalar_one_or_none()
        if max_role is not None and max_role > composed_at:
            return True

    ach_uuid_strs: set[str] = set()
    for ach_uuids in (row.achievement_ids_by_role or {}).values():
        for s in ach_uuids:
            ach_uuid_strs.add(s)
    if ach_uuid_strs:
        try:
            ach_uuids_set = {UUID(s) for s in ach_uuid_strs}
        except (TypeError, ValueError):
            ach_uuids_set = set()
        if ach_uuids_set:
            max_ach = db.execute(
                select(func.max(Achievement.updated_at)).where(Achievement.id.in_(ach_uuids_set))
            ).scalar_one_or_none()
            if max_ach is not None and max_ach > composed_at:
                return True

    return False


def _validate_cv_configuration(
    db: Session,
    account_id: UUID,
    role_ids: list[UUID] | None,
    achievement_ids_by_role: dict[str, list[str]] | None,
) -> None:
    """Phase E validation: every role_id must belong to the account; every
    key in achievement_ids_by_role must appear in role_ids; every
    achievement UUID must belong to the account AND its row's role_id must
    match the key it appears under. Mirrors _verify_role_belongs_to_account
    from Phase C, extended to the per-role achievement mapping.
    """
    if role_ids:
        owned = set(
            db.execute(
                select(CareerRole.id).where(
                    CareerRole.account_id == account_id, CareerRole.id.in_(role_ids)
                )
            ).scalars().all()
        )
        for rid in role_ids:
            if rid not in owned:
                raise HTTPException(
                    status_code=422,
                    detail=f"role_id {rid} does not belong to this account",
                )

    if achievement_ids_by_role:
        role_id_strs = {str(rid) for rid in (role_ids or [])}
        ach_uuid_strs: set[str] = set()
        for role_uuid_str, ach_uuids in achievement_ids_by_role.items():
            if role_id_strs and role_uuid_str not in role_id_strs:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"achievement_ids_by_role key {role_uuid_str} is not in role_ids — "
                        "every key must reference a role you selected for this CV"
                    ),
                )
            for s in ach_uuids:
                ach_uuid_strs.add(s)

        if ach_uuid_strs:
            try:
                ach_uuids_set = {UUID(s) for s in ach_uuid_strs}
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"achievement_ids_by_role contains non-UUID value: {exc}",
                ) from exc
            rows = db.execute(
                select(Achievement.id, Achievement.role_id).where(
                    Achievement.account_id == account_id,
                    Achievement.id.in_(ach_uuids_set),
                )
            ).all()
            owned_with_role = {aid_: rid_ for aid_, rid_ in rows}
            for role_uuid_str, ach_uuids in achievement_ids_by_role.items():
                role_uuid = UUID(role_uuid_str)
                for s in ach_uuids:
                    a_uuid = UUID(s)
                    if a_uuid not in owned_with_role:
                        raise HTTPException(
                            status_code=422,
                            detail=f"achievement_id {a_uuid} does not belong to this account",
                        )
                    if owned_with_role[a_uuid] != role_uuid:
                        raise HTTPException(
                            status_code=422,
                            detail=(
                                f"achievement_id {a_uuid} is not linked to role {role_uuid} — "
                                "fix the role link in the Achievements tab first"
                            ),
                        )
