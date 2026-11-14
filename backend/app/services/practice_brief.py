"""The coach's "before the session" brief for one client.

What a coach needs before a session is not the whole workspace — it is
*where is this person, and what moved since I last looked*. This module
assembles that from data the client has chosen to share, and nothing else:

  * each section is built only when its scope is on (the caller passes the
    link; a section whose scope is off is `None`, not an empty object, so the
    UI can say "not shared" rather than "nothing here");
  * no model call — it is counts, dates and titles the client already wrote,
    so it adds no cost and no new prompt surface;
  * it never reads AI-coach sessions, memory, mood, reflections or
    personality results. Not "does not return": does not query.

The builders are pure functions over already-loaded rows so they can be
tested without a database; `build_brief` is the thin loader in front.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.job import Job
from app.models.practitioner_action import PractitionerAction
from app.models.practitioner_link import PractitionerLink
from app.models.strategy import CareerBaseDoc, CareerBrief, MasterCV, PositioningDoc

#: How many titles a "what's new" list carries. A brief is a glance.
MAX_ITEMS = 5
#: Pipeline columns, in the order the board shows them.
PIPELINE_ORDER = ("to_assess", "applied", "interview", "offer", "rejected")


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _after(value: datetime | None, since: datetime | None) -> bool:
    """True when `value` is later than `since`. With no `since` (the coach
    has never marked this client as reviewed) nothing counts as "new" — the
    whole brief is new, and flagging every row would be noise."""
    value, since = _aware(value), _aware(since)
    return value is not None and since is not None and value > since


def _has_text(value: str | None) -> bool:
    return bool((value or "").strip())


def profile_section(
    *,
    career_base: Any | None,
    roles: Iterable[Any],
    achievements: Iterable[Any],
    since: datetime | None,
) -> dict:
    roles = list(roles)
    achievements = list(achievements)
    new = sorted(
        (a for a in achievements if _after(a.created_at, since)),
        key=lambda a: _aware(a.created_at),
        reverse=True,
    )
    return {
        "has_career_base": _has_text(getattr(career_base, "content_md", None)),
        "career_base_updated_at": _aware(getattr(career_base, "updated_at", None)),
        "career_base_changed": _after(getattr(career_base, "updated_at", None), since),
        "roles": len(roles),
        "achievements": len(achievements),
        # An achievement without a number is the most common gap a coach
        # works on, so the brief surfaces how many still lack one.
        "achievements_without_metric": sum(1 for a in achievements if not _has_text(a.metric)),
        "new_achievements": [a.title for a in new[:MAX_ITEMS]],
        "new_achievements_count": len(new),
    }


def strategy_section(
    *,
    positioning: Any | None,
    career_brief: Any | None,
    master_cvs: Iterable[Any],
    since: datetime | None,
) -> dict:
    cvs = [cv for cv in master_cvs if _has_text(cv.content_md)]
    return {
        "has_positioning": _has_text(getattr(positioning, "content_md", None)),
        "positioning_updated_at": _aware(getattr(positioning, "updated_at", None)),
        "positioning_changed": _has_text(getattr(positioning, "content_md", None))
        and _after(getattr(positioning, "updated_at", None), since),
        "has_career_brief": _has_text(getattr(career_brief, "content_md", None)),
        "career_brief_composed_at": _aware(getattr(career_brief, "composed_at", None)),
        "career_brief_changed": _after(getattr(career_brief, "composed_at", None), since),
        "master_cvs": [
            {
                "variant": cv.variant,
                "title": cv.title or "",
                "updated_at": _aware(cv.updated_at),
                "changed": _after(cv.updated_at, since),
            }
            for cv in cvs
        ],
    }


def search_section(*, jobs: Iterable[Any], since: datetime | None) -> dict:
    jobs = list(jobs)
    counts = Counter(j.status for j in jobs)

    def _label(j: Any) -> dict:
        return {"id": j.id, "title": j.title or "", "company": j.company or ""}

    applied = sorted(
        (j for j in jobs if _after(j.applied_at, since)),
        key=lambda j: _aware(j.applied_at),
        reverse=True,
    )
    outcomes = sorted(
        (j for j in jobs if j.outcome_reason and _after(j.outcome_recorded_at, since)),
        key=lambda j: _aware(j.outcome_recorded_at),
        reverse=True,
    )
    return {
        "total": len(jobs),
        "by_status": {s: counts.get(s, 0) for s in PIPELINE_ORDER},
        "in_interview": [_label(j) for j in jobs if j.status == "interview"][:MAX_ITEMS],
        "open_offers": [
            _label(j) for j in jobs
            if j.status == "offer" and j.outcome_reason not in ("accepted", "declined")
        ][:MAX_ITEMS],
        "applied_since": [_label(j) for j in applied[:MAX_ITEMS]],
        "applied_since_count": len(applied),
        # The reason only — never the client's free-text outcome note.
        "outcomes_since": [
            {**_label(j), "outcome_reason": j.outcome_reason} for j in outcomes[:MAX_ITEMS]
        ],
        "outcomes_since_count": len(outcomes),
    }


def actions_section(
    *, actions: Iterable[Any], since: datetime | None, today: date | None = None
) -> dict:
    """The coach's own actions for this client: how many are open, how many
    are past their date, and which were answered since the last review.
    Not gated on a share scope — the coach wrote them."""
    actions = list(actions)
    today = today or datetime.now(UTC).date()
    open_actions = [a for a in actions if a.status == "open"]

    def _answered(status: str) -> list[Any]:
        return sorted(
            (a for a in actions if a.status == status and _after(a.resolved_at, since)),
            key=lambda a: _aware(a.resolved_at),
            reverse=True,
        )

    done, dropped = _answered("done"), _answered("dropped")
    return {
        "open": len(open_actions),
        "overdue": sum(1 for a in open_actions if a.due_date and a.due_date < today),
        "done_since": [a.text for a in done[:MAX_ITEMS]],
        "done_since_count": len(done),
        "dropped_since": [a.text for a in dropped[:MAX_ITEMS]],
        "dropped_since_count": len(dropped),
    }


def stage(*, profile: dict | None, strategy: dict | None, search: dict | None) -> str:
    """Where the client is, from what they share: `search` > `strategy` >
    `profile` > `starting`. Deliberately coarse, and `unknown` when nothing
    is shared — the brief must not imply a stage it cannot see."""
    if profile is None and strategy is None and search is None:
        return "unknown"
    if search and (
        search["by_status"]["applied"]
        or search["by_status"]["interview"]
        or search["by_status"]["offer"]
    ):
        return "search"
    if strategy and (
        strategy["has_positioning"] or strategy["has_career_brief"] or strategy["master_cvs"]
    ):
        return "strategy"
    if profile and (profile["has_career_base"] or profile["roles"] or profile["achievements"]):
        return "profile"
    return "starting"


def build_brief(db: Session, link: PractitionerLink) -> dict:
    """Assemble the brief for an ACTIVE link. The caller obtained `link` from
    `deps.client_access()`, so ownership and status are already checked;
    this function applies the per-scope filter by not loading what is off."""
    client_id: UUID = link.client_account_id
    # "Since" is the coach's own marker; before they have set one, the date
    # the client accepted is the natural starting point.
    since = link.last_viewed_at or link.responded_at

    profile = strategy = search = None
    if link.share_profile:
        profile = profile_section(
            career_base=db.execute(
                select(CareerBaseDoc).where(CareerBaseDoc.account_id == client_id)
            ).scalar_one_or_none(),
            roles=db.execute(
                select(CareerRole).where(CareerRole.account_id == client_id)
            ).scalars().all(),
            achievements=db.execute(
                select(Achievement).where(Achievement.account_id == client_id)
            ).scalars().all(),
            since=since,
        )
    if link.share_strategy:
        strategy = strategy_section(
            positioning=db.execute(
                select(PositioningDoc).where(PositioningDoc.account_id == client_id)
            ).scalar_one_or_none(),
            career_brief=db.execute(
                select(CareerBrief).where(CareerBrief.account_id == client_id)
            ).scalar_one_or_none(),
            master_cvs=db.execute(
                select(MasterCV).where(MasterCV.account_id == client_id).order_by(MasterCV.variant)
            ).scalars().all(),
            since=since,
        )
    if link.share_search:
        search = search_section(
            jobs=db.execute(select(Job).where(Job.account_id == client_id)).scalars().all(),
            since=since,
        )
    actions = actions_section(
        actions=db.execute(
            select(PractitionerAction).where(PractitionerAction.link_id == link.id)
        ).scalars().all(),
        since=since,
    )
    return {
        "since": _aware(since),
        "stage": stage(profile=profile, strategy=strategy, search=search),
        "actions": actions,
        "profile": profile,
        "strategy": strategy,
        "search": search,
    }
