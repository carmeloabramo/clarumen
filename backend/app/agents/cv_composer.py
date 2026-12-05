"""Master CV composer — Phase 1.7 / Phase E.

Composes a master CV from a saved configuration (role_ids + per-role
achievement selection + target audience + optional positioning override).
The output is markdown that gets persisted into ``MasterCV.content_md``
and read by the downstream tailoring/cover_letter agents and the
``_strategy_context`` block — same read contract as before. Only the
*origin* of ``content_md`` changes: hand-written → LLM-composed.

A note on the strategy context: ``_strategy_context`` itself includes
``MasterCV.content_md`` for every slot. On the first compose for a
freshly-seeded account, content_md is empty — fine. On a re-compose,
the LLM sees the previous output as context and can iterate without
losing prior framing. The cv_composer prompt is written to be aware
of this (treat the existing content_md as the prior draft to refine,
not as ground truth competing with the selected roles/achievements).
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_cv_language,
    _language_directive,
    _strategy_context,
    call,
    get_prompt,
)
from app.models.account import Account
from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.strategy import PositioningDoc
from app.services.cv_header import apply_profile_header


def _format_user_prompt(
    *,
    target_audience: str | None,
    positioning: str,
    selected_roles: list[CareerRole],
    achievements_by_role: dict[UUID, list[Achievement]],
) -> str:
    """Assemble the user-side prompt block. Pure function — no DB access,
    no LLM call. Returns the markdown the LLM sees AFTER the cached
    strategy_context system block.
    """
    parts: list[str] = ["# Master CV composition request", ""]

    if target_audience:
        parts.append(f"**Target audience:** {target_audience}")
    else:
        parts.append(
            "**Target audience:** (none specified — write a generic master CV "
            "the candidate can later tailor for any role in their target band)"
        )
    parts.append("")

    parts.append("## Positioning to lead with")
    parts.append(positioning.strip() or "(no positioning provided — infer from the selected roles)")
    parts.append("")

    parts.append("## Selected roles (in this order)")
    if not selected_roles:
        parts.append(
            "(no roles selected — compose a one-page summary CV from the "
            "candidate's overall career base, without an Experience section)"
        )
    for role in selected_roles:
        # Compact role label; the full role detail is in the strategy_context
        # system block. The composer reads both.
        parts.append("")
        parts.append(f"### {role.title} at {role.company}")
        if role.summary:
            parts.append(role.summary.strip())
        achievements = achievements_by_role.get(role.id, [])
        if achievements:
            parts.append("")
            parts.append("**Selected achievements for this role:**")
            for a in achievements:
                bullet = f"- {a.title}"
                if a.metric:
                    bullet += f" — _{a.metric}_"
                parts.append(bullet)
                if a.context:
                    parts.append(f"  ({a.context.strip()})")

    return "\n".join(parts)


def compose_master_cv(
    db: Session,
    account_id: UUID,
    *,
    role_ids: list[UUID],
    achievement_ids_by_role: dict[str, list[str]],
    target_audience: str | None,
    positioning_override: str | None,
    effort_override: str | None = None,
) -> str:
    """Run the cv_composer agent. Returns the generated markdown.

    The caller (the API layer) persists the result into
    ``MasterCV.content_md``. We don't write to the DB here — the agent
    is a pure transform, matching the ``generate_linkedin`` precedent
    from Phase D.
    """
    # Load selected roles in the order the user specified (the array order
    # in role_ids is the display order in the CV).
    if role_ids:
        rows = db.execute(
            select(CareerRole).where(
                CareerRole.account_id == account_id, CareerRole.id.in_(role_ids)
            )
        ).scalars().all()
        by_id = {r.id: r for r in rows}
        selected_roles: list[CareerRole] = [by_id[rid] for rid in role_ids if rid in by_id]
    else:
        selected_roles = []

    # Load the achievements the user selected per role. Filter to those that
    # actually belong to the account; defensive against stale UUIDs the
    # frontend might cache after deletion. Preserve the per-role ordering
    # the user encoded in achievement_ids_by_role[role_id] — the list-of-UUIDs
    # shape carries an implicit ordering that the user's expectation will
    # naturally lean on ("the first achievement I checked should appear first").
    achievement_ids: list[UUID] = []
    for ach_uuid_strs in achievement_ids_by_role.values():
        for s in ach_uuid_strs:
            try:
                achievement_ids.append(UUID(s))
            except (TypeError, ValueError):
                continue
    achievements_by_role: dict[UUID, list[Achievement]] = {}
    if achievement_ids:
        ach_rows = db.execute(
            select(Achievement).where(
                Achievement.account_id == account_id,
                Achievement.id.in_(achievement_ids),
            )
        ).scalars().all()
        by_id: dict[UUID, Achievement] = {a.id: a for a in ach_rows if a.role_id is not None}
        # Build per-role lists in the user's selected order, not the DB
        # return order. Skip UUIDs that didn't resolve (deleted, not owned,
        # or role_id is NULL — defensive).
        for role_uuid_str, ach_uuid_strs in achievement_ids_by_role.items():
            try:
                role_id = UUID(role_uuid_str)
            except (TypeError, ValueError):
                continue
            ordered: list[Achievement] = []
            for s in ach_uuid_strs:
                try:
                    a = by_id.get(UUID(s))
                except (TypeError, ValueError):
                    continue
                if a is not None and a.role_id == role_id:
                    ordered.append(a)
            if ordered:
                achievements_by_role[role_id] = ordered

    # Auto-select default: a selected role with no explicit (non-empty)
    # achievement list means "include ALL of that role's achievements". This
    # is the single chokepoint every compose path flows through (manual UI,
    # coach save-to-library, future API), so the default lives here instead of
    # being duplicated per caller — it also fixes coach CVs, which set
    # achievement_ids_by_role={} and previously shipped with no achievement
    # evidence. Power-user subsetting/ordering is preserved above: a role only
    # falls through to "all" when its list was left empty or absent.
    roles_needing_defaults = [r.id for r in selected_roles if r.id not in achievements_by_role]
    if roles_needing_defaults:
        default_rows = db.execute(
            select(Achievement)
            .where(
                Achievement.account_id == account_id,
                Achievement.role_id.in_(roles_needing_defaults),
            )
            .order_by(Achievement.role_id, Achievement.created_at.desc())
        ).scalars().all()
        for a in default_rows:
            if a.role_id is not None:
                achievements_by_role.setdefault(a.role_id, []).append(a)

    # Resolve positioning: explicit override first, then the user's default
    # PositioningDoc content_md, then empty (the prompt handles that fallback).
    if positioning_override and positioning_override.strip():
        positioning = positioning_override
    else:
        pos = db.execute(
            select(PositioningDoc).where(PositioningDoc.account_id == account_id)
        ).scalar_one_or_none()
        positioning = (pos.content_md if pos else "") or ""

    user_text = _format_user_prompt(
        target_audience=target_audience,
        positioning=positioning,
        selected_roles=selected_roles,
        achievements_by_role=achievements_by_role,
    )

    strategy = _strategy_context(db, account_id, include_mood=False)
    system: list[dict] = [
        {"type": "text", "text": get_prompt(db, "cv_composer")},
        {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
    ]
    directive = _language_directive(_account_cv_language(db, account_id))
    if directive:
        system.append({"type": "text", "text": directive})

    meta: dict[str, Any] = {}
    md = call(
        "cv_composer",
        db,
        account_id,
        system_blocks=system,
        user_text=user_text,
        max_tokens=9000,
        prompt_kind="cv_composer",
        effort_override=effort_override,
        meta=meta,
    )
    if meta.get("stop_reason") == "max_tokens":
        # A response cut off mid-generation is a syntactically-plausible but
        # semantically broken partial CV — persisting it into
        # MasterCV.content_md would silently corrupt the candidate's master
        # CV. Fail loud instead; the caller/API layer surfaces this as a
        # retryable error rather than a CV that looks fine until you scroll
        # to the bottom and it just stops mid-sentence.
        raise LLMError(
            "cv_composer output truncated at max_tokens — refusing to "
            "persist a partial master CV"
        )
    if not md.strip():
        raise LLMError("cv_composer returned empty markdown")
    # Authoritative contact header from the structured profile (supersedes any
    # header the model echoed from the raw career-base / prior draft).
    return apply_profile_header(md.strip(), db.get(Account, account_id))
