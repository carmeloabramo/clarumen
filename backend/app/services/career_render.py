from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.linkedin_profile import LinkedInProfile
from app.models.strategy import AchievementDoc, CareerBaseDoc, LinkedInDoc


def _format_date(d: date | None, *, current_label: str = "Present") -> str:
    if d is None:
        return current_label
    return d.strftime("%b %Y")


def _date_range(start: date | None, end: date | None) -> str:
    """"Jan 2020 – Present", or just the end side when the start is unknown
    (an undated import the user hasn't filled in yet)."""
    if start is None:
        return _format_date(end) if end else ""
    return f"{_format_date(start)} – {_format_date(end)}"


def _format_role(role: CareerRole) -> str:
    header = f"## {role.company}"
    title_line = f"### {role.title}"
    dates = _date_range(role.start_date, role.end_date)
    meta_bits = [dates] if dates else []
    if role.location:
        meta_bits.append(role.location)
    if role.employment_type:
        meta_bits.append(role.employment_type)
    meta = " · ".join(meta_bits)

    lines = [header, title_line, meta]
    if role.summary:
        lines += ["", role.summary.strip()]

    # Per-role achievement bullets used to come from the JSONB column on
    # career_roles. Phase E dropped that column (migration 0037);
    # achievements now live in their own structured table (Phase C) and
    # are rendered by render_achievement_doc_md into the "Achievement
    # library" section of _strategy_context, with role labels. No
    # duplication needed here.
    return "\n".join(lines)


def render_career_base_md(db: Session, account_id: UUID) -> str:
    """Reconstruct the markdown that _strategy_context reads from
    career_base_docs.content_md, using the structured career_roles table as
    the source of truth.

    Sorted reverse-chronological by start_date. Current roles (end_date NULL)
    surface first when start_dates tie, since they're typically the role the
    user wants the LLM to weight.
    """
    roles = (
        db.execute(
            select(CareerRole)
            .where(CareerRole.account_id == account_id)
            .order_by(
                CareerRole.start_date.desc().nulls_last(),
                CareerRole.end_date.is_(None).desc(),
                CareerRole.end_date.desc(),
                # Stable order for undated roles (0220): the rendered Career
                # Base must not reshuffle between runs.
                CareerRole.created_at,
                CareerRole.id,
            )
        )
        .scalars()
        .all()
    )
    if not roles:
        return ""
    return "\n\n".join(_format_role(r) for r in roles).strip()


def sync_career_base_doc(db: Session, account_id: UUID) -> None:
    """Regenerate career_base_docs.content_md from career_roles. Called by API
    write paths after any role create/update/delete commits, so that
    _strategy_context keeps reading a current snapshot without itself
    needing to know about career_roles.

    Documented staleness gap: this sync runs on role mutations, not on
    field-level reads of company/title from other tables. The Phase 1.7
    ADR explicitly accepts that achievement cards linked to a role show
    the role's labels frozen at last-edit time until the achievement is
    re-saved. Cross-table triggers would solve the staleness at the cost
    of coupling the agent-context layer to schema details — rejected.
    """
    md = render_career_base_md(db, account_id)
    row = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == account_id)
    ).scalar_one_or_none()
    if row is None:
        row = CareerBaseDoc(account_id=account_id, content_md=md)
        db.add(row)
    else:
        row.content_md = md
    db.commit()


def _format_achievement(a: Achievement, role_label: str | None) -> str:
    lines: list[str] = [f"## {a.title}"]
    if role_label:
        lines.append(f"_at {role_label}_")
    if a.context:
        lines += ["", a.context.strip()]
    if a.metric:
        lines += ["", f"**Impact:** {a.metric.strip()}"]
    if a.skills:
        lines += ["", f"**Skills:** {', '.join(a.skills)}"]
    return "\n".join(lines)


def render_achievement_doc_md(db: Session, account_id: UUID) -> str:
    """Reconstruct the markdown that _strategy_context reads from
    achievement_docs.content_md, using the structured achievements table as
    the source of truth.

    Achievements with a role_id get a "_at <Company - Title>_" label so the
    LLM has the same role-grounding it would see from a free-text
    Situation/Action/Impact write-up. Achievements without a role are still
    valid (they're cross-cutting wins) and just omit the label.
    """
    rows = (
        db.execute(
            select(Achievement)
            .where(Achievement.account_id == account_id)
            .order_by(Achievement.created_at.desc())
        )
        .scalars()
        .all()
    )
    if not rows:
        return ""
    role_ids = {r.role_id for r in rows if r.role_id}
    role_labels: dict[UUID, str] = {}
    if role_ids:
        role_rows = db.execute(
            select(CareerRole).where(CareerRole.id.in_(role_ids))
        ).scalars().all()
        role_labels = {r.id: f"{r.company} — {r.title}" for r in role_rows}
    return "\n\n".join(
        _format_achievement(a, role_labels.get(a.role_id) if a.role_id else None)
        for a in rows
    ).strip()


def render_linkedin_doc_md(profile: LinkedInProfile, roles: list[CareerRole]) -> str:
    """Reconstruct the markdown that the export endpoint reads from
    linkedin_docs.content_md, using the structured linkedin_profiles row
    as the source of truth plus career_roles for the Experience section.

    Unlike the other render helpers, this output is NOT read by
    _strategy_context — LinkedIn is an output artifact, not LLM context
    input. The rendered markdown exists purely so the export JSON keeps
    a single source of truth for the LinkedIn surface.
    """
    lines: list[str] = ["# LinkedIn Profile", ""]
    headline = (profile.headline or "").strip()
    if headline:
        lines += ["## Headline", "", headline, ""]
    about = (profile.about or "").strip()
    if about:
        lines += ["## About", "", about, ""]
    if roles:
        lines.append("## Experience")
        for r in roles:
            dates = _date_range(r.start_date, r.end_date)
            lines += ["", f"### {r.title} at {r.company}"] + (["", dates] if dates else [])
            if r.summary:
                lines += ["", r.summary.strip()]
    skills = profile.top_skills or []
    if skills:
        lines += ["", "## Skills", ""]
        lines += [f"- {s}" for s in skills]
    featured = (profile.featured_md or "").strip()
    if featured:
        lines += ["", "## Featured", "", featured]
    return "\n".join(lines).strip()


def sync_linkedin_doc(db: Session, account_id: UUID) -> None:
    """Regenerate linkedin_docs.content_md from the structured
    linkedin_profiles row + career_roles. Called by API write paths after
    any LinkedIn field mutation so the export endpoint and any legacy
    consumer keep reading a current snapshot.
    """
    profile = db.execute(
        select(LinkedInProfile).where(LinkedInProfile.account_id == account_id)
    ).scalar_one_or_none()
    if profile is None:
        md = ""
    else:
        roles = (
            db.execute(
                select(CareerRole)
                .where(CareerRole.account_id == account_id)
                .order_by(
                    CareerRole.start_date.desc().nulls_last(),
                    CareerRole.end_date.is_(None).desc(),
                    CareerRole.end_date.desc(),
                    CareerRole.created_at,
                    CareerRole.id,
                )
            )
            .scalars()
            .all()
        )
        md = render_linkedin_doc_md(profile, roles)

    row = db.execute(
        select(LinkedInDoc).where(LinkedInDoc.account_id == account_id)
    ).scalar_one_or_none()
    if row is None:
        row = LinkedInDoc(account_id=account_id, content_md=md)
        db.add(row)
    else:
        row.content_md = md
    db.commit()


def sync_achievement_doc(db: Session, account_id: UUID) -> None:
    """Regenerate achievement_docs.content_md from the structured achievements
    table. Called by the achievements API write paths so _strategy_context
    continues reading the same column without learning about the new table.

    Staleness note: the role labels embedded in each achievement
    ("_at <Company — Title>_") are frozen at the last `sync_achievement_doc`
    call. If the user renames the role, achievement cards still show the
    old label until any achievement linked to that role is re-saved. Same
    documented gap as sync_career_base_doc — rejected fixing it via a
    role-write trigger because that would re-couple the agent-context
    layer to the structural change Phase 1.7 deliberately isolated.
    """
    md = render_achievement_doc_md(db, account_id)
    row = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == account_id)
    ).scalar_one_or_none()
    if row is None:
        row = AchievementDoc(account_id=account_id, content_md=md)
        db.add(row)
    else:
        row.content_md = md
    db.commit()
