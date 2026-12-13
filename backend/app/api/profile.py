"""Profile preferences API (migration 0227).

The user-facing half of the preferences layer: list, add, edit, confirm,
dismiss and delete. Only confirmed rows reach the agents (see
`agents._strategy_context` via `services.profile_preferences`). There is deliberately no
"confirm all": each suggestion is confirmed on its own, the same rule as the
coach's career-data proposals.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_account_id
from app.db import get_db
from app.models.profile_preference import ProfilePreference
from app.services import injection_filter
from app.services import profile_preferences as prefs

router = APIRouter(prefix="/profile", tags=["profile"])


class PreferenceOut(BaseModel):
    id: UUID
    text: str
    status: Literal["suggested", "confirmed", "dismissed"]
    origin: Literal["user", "nightly", "coach", "mcp"]
    evidence: list[dict]
    rationale: str | None
    created_at: datetime
    resolved_at: datetime | None

    @classmethod
    def from_model(cls, p: ProfilePreference) -> PreferenceOut:
        return cls(
            id=p.id,
            text=p.text,
            status=p.status,  # type: ignore[arg-type]
            origin=p.origin,  # type: ignore[arg-type]
            evidence=list(p.evidence or []),
            rationale=p.rationale,
            created_at=p.created_at,
            resolved_at=p.resolved_at,
        )


class PreferenceCreate(BaseModel):
    text: str = Field(min_length=1, max_length=prefs.MAX_TEXT_CHARS)


class PreferencePatch(BaseModel):
    text: str = Field(min_length=1, max_length=prefs.MAX_TEXT_CHARS)


def _pref_for(db: Session, pref_id: UUID, aid: UUID) -> ProfilePreference:
    p = db.get(ProfilePreference, pref_id)
    if not p or p.account_id != aid:
        raise HTTPException(status_code=404, detail="Preference not found")
    return p


def _flag(db: Session, aid: UUID, endpoint: str, text: str) -> None:
    """Preferences reach every agent, so user text passes the same injection
    filter as memory edits. Flag, never block: the strategy block wraps it in
    <user_data> regardless."""
    matched = injection_filter.scan(text)
    if matched:
        injection_filter.flag(db, aid, endpoint, "text", text, matched)


def _clean(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        raise HTTPException(status_code=422, detail="Preference text cannot be empty")
    return cleaned


def _require_room(db: Session, aid: UUID) -> None:
    if prefs.confirmed_count(db, aid) >= prefs.MAX_CONFIRMED:
        raise HTTPException(
            status_code=422,
            detail=(
                f"You can keep up to {prefs.MAX_CONFIRMED} preferences. "
                "Remove one to add another."
            ),
        )


@router.get("/preferences", response_model=list[PreferenceOut])
def list_preferences(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[PreferenceOut]:
    """Confirmed and suggested preferences, confirmed first. Dismissed rows
    are internal (they stop repeat suggestions) and are not listed."""
    rows = db.execute(
        select(ProfilePreference)
        .where(
            ProfilePreference.account_id == aid,
            ProfilePreference.status != "dismissed",
        )
        .order_by(
            (ProfilePreference.status == "suggested").asc(),
            ProfilePreference.created_at,
            ProfilePreference.id,
        )
    ).scalars()
    return [PreferenceOut.from_model(p) for p in rows]


@router.post("/preferences", response_model=PreferenceOut, status_code=201)
def add_preference(
    body: PreferenceCreate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> PreferenceOut:
    """A preference the user typed is confirmed by definition."""
    text = _clean(body.text)
    _require_room(db, aid)
    now = datetime.now(UTC)
    p = ProfilePreference(
        account_id=aid, text=text, status="confirmed", origin="user", evidence=[],
        resolved_at=now,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    _flag(db, aid, "POST /profile/preferences", text)
    from app.services.analytics import track

    track("profile_preference_added", account_id=aid)
    return PreferenceOut.from_model(p)


@router.patch("/preferences/{pref_id}", response_model=PreferenceOut)
def edit_preference(
    pref_id: UUID,
    body: PreferencePatch,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> PreferenceOut:
    """Edit the wording. Editing a suggestion confirms it: the line is now in
    the user's own words."""
    p = _pref_for(db, pref_id, aid)
    if p.status == "dismissed":
        raise HTTPException(status_code=409, detail="Preference was dismissed")
    text = _clean(body.text)
    if p.status == "suggested":
        _require_room(db, aid)
        p.status = "confirmed"
        p.resolved_at = datetime.now(UTC)
    p.text = text
    db.commit()
    db.refresh(p)
    _flag(db, aid, "PATCH /profile/preferences/{id}", text)
    return PreferenceOut.from_model(p)


@router.post("/preferences/{pref_id}/confirm", response_model=PreferenceOut)
def confirm_preference(
    pref_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> PreferenceOut:
    p = _pref_for(db, pref_id, aid)
    if p.status != "suggested":
        raise HTTPException(status_code=409, detail=f"Preference is {p.status}, not suggested")
    _require_room(db, aid)
    p.status = "confirmed"
    p.resolved_at = datetime.now(UTC)
    db.commit()
    db.refresh(p)
    from app.services.analytics import track

    track("profile_preference_confirmed", account_id=aid, properties={"origin": p.origin})
    return PreferenceOut.from_model(p)


@router.post("/preferences/{pref_id}/dismiss", response_model=PreferenceOut)
def dismiss_preference(
    pref_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> PreferenceOut:
    p = _pref_for(db, pref_id, aid)
    if p.status != "suggested":
        raise HTTPException(status_code=409, detail=f"Preference is {p.status}, not suggested")
    p.status = "dismissed"
    p.resolved_at = datetime.now(UTC)
    db.commit()
    db.refresh(p)
    from app.services.analytics import track

    track("profile_preference_dismissed", account_id=aid, properties={"origin": p.origin})
    return PreferenceOut.from_model(p)


@router.delete("/preferences/{pref_id}", status_code=204)
def delete_preference(
    pref_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    """Remove a confirmed preference: a hard delete, the user owns it."""
    p = _pref_for(db, pref_id, aid)
    db.delete(p)
    db.commit()
    return Response(status_code=204)
