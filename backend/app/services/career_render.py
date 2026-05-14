from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.career_role import CareerRole
from app.models.strategy import CareerBaseDoc


def _format_date(d: date | None, *, current_label: str = "Present") -> str:
    if d is None:
        return current_label
    return d.strftime("%b %Y")


def _format_role(role: CareerRole) -> str:
    header = f"## {role.company}"
    title_line = f"### {role.title}"
    dates = f"{_format_date(role.start_date)} – {_format_date(role.end_date)}"
    meta_bits = [dates]
    if role.location:
        meta_bits.append(role.location)
    if role.employment_type:
        meta_bits.append(role.employment_type)
    meta = " · ".join(meta_bits)

    lines = [header, title_line, meta]
    if role.summary:
        lines += ["", role.summary.strip()]

    bullets: list[str] = []
    for item in role.achievements or []:
        if not isinstance(item, dict):
            continue
        text = (item.get("text") or "").strip()
        if not text:
            continue
        metric = (item.get("metric") or "").strip()
        bullet = f"- {text}"
        if metric:
            bullet += f" — _{metric}_"
        bullets.append(bullet)
    if bullets:
        lines += ["", "**Achievements:**", *bullets]

    return "\n".join(lines)


def render_career_base_md(db: Session, profile_id: UUID) -> str:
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
            .where(CareerRole.profile_id == profile_id)
            .order_by(
                CareerRole.start_date.desc(),
                CareerRole.end_date.is_(None).desc(),
                CareerRole.end_date.desc(),
            )
        )
        .scalars()
        .all()
    )
    if not roles:
        return ""
    return "\n\n".join(_format_role(r) for r in roles).strip()


def sync_career_base_doc(db: Session, profile_id: UUID) -> None:
    """Regenerate career_base_docs.content_md from career_roles. Called by API
    write paths after any role create/update/delete commits, so that
    _strategy_context keeps reading a current snapshot without itself
    needing to know about career_roles.
    """
    md = render_career_base_md(db, profile_id)
    row = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.profile_id == profile_id)
    ).scalar_one_or_none()
    if row is None:
        row = CareerBaseDoc(profile_id=profile_id, content_md=md)
        db.add(row)
    else:
        row.content_md = md
    db.commit()
