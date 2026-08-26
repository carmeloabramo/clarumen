"""Funnel-event ingress endpoints.

The only event that doesn't have a natural backend choke point is the
upgrade-click — the user clicks a button on the Billing page; the backend
needs the event but otherwise has nothing to do for the request. So the
frontend POSTs here before navigating away.

Every other B18 funnel event fires inline at its handler in
``api/accounts.py``, ``api/coach.py``, ``api/jobs.py``, and
``services/quotas.py``. See ``docs/15-uat-readiness-assessment.md`` line 292
for the seven event names + ``services/funnel.py`` for the admin
aggregation that reads from the ``events`` table.
"""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import current_account_id
from app.services import rate_limit
from app.services.analytics import track

router = APIRouter(prefix="/funnel", tags=["funnel"])

# Plan enum — keeps the property values controlled so the cohort report
# doesn't fan out across typos like "pro-monthly" / "pro_monthly" /
# "promonthly".
#
# MUST match the plans `api/billing.py::CheckoutBody` actually sells. It did not
# until 2026-08-25: this listed retired `pro_annual` and omitted
# `pro_quarterly`, while `Billing.tsx` posts `pro_quarterly` — so every
# upgrade-click on the 3-month pass 422'd into the frontend's fire-and-forget
# `.catch()`, losing the funnel data for one of the two plans silently.
# `tests/api/test_funnel_plans_match_billing.py` pins the two together.
UpgradePlan = Literal["pro_monthly", "pro_quarterly"]


class UpgradeClickIn(BaseModel):
    plan: UpgradePlan
    # Where the click came from — "billing_page" today, future "quota_modal"
    # / "post_synthesis_cta" / etc. Free-form but capped so the analytics
    # JSONB doesn't accept long blobs.
    source: str | None = Field(default=None, max_length=64)


@router.post("/upgrade-click", status_code=204)
def upgrade_click(
    body: UpgradeClickIn,
    aid: UUID = Depends(current_account_id),
) -> Response:
    # Frontend wires the click to this endpoint with no retry. A stuck button
    # or a console-spamming user shouldn't pollute the funnel; 60 clicks per
    # hour is roughly two orders of magnitude above any plausible legitimate
    # rate. Same scope-key shape as the B6 heavy_llm cap.
    rate_limit.check_keyed("upgrade_click", str(aid), 60, 3600)
    track(
        "upgrade_clicked",
        account_id=aid,
        properties={"plan": body.plan, "source": body.source},
    )
    return Response(status_code=204)


# P4 "measure before cutting" — per-surface / per-tab view telemetry.
#
# Surface vocabulary is a closed Literal (same rationale as UpgradePlan:
# no fan-out across typos), and tabs are validated against the per-surface
# allowlist below, mirroring the frontend's own tab unions
# (StrategyLibrary VALID_TABS, JobDetail TAB_KEYS). Keep the three in sync
# — test_surface_view.py pins Surface == SURFACE_TABS.keys().
#
# Privacy contract (Privacy.tsx "usage data" + the Art. 6(1)(f) claim):
# authenticated-only, first-party, stored in the in-house events table,
# rendered ONLY as aggregates in /admin/analytics, and anonymised by the
# 90-day retention sweep (services/retention.py). No cookies, no
# third-party SDK — per the PostHog-vs-in-house ADR in docs/13-decisions.md.
#
# Index note: the admin aggregate filters on event='surface_viewed'
# (covered by ix_events_event_created) then group-bys properties->>'surface'
# as a seq scan over that slice. Fine at beta volume; add an expression
# index in a migration when it isn't.
Surface = Literal[
    "home",
    "coach",
    "career_base",
    "strategy",
    "board",
    "job_detail",
    "personality",
    "programs",
    "help",
    "coach_session_view",
]

SURFACE_TABS: dict[str, frozenset[str] | None] = {
    "home": None,
    "coach": None,
    "career_base": None,
    "strategy": frozenset({"cvs", "achievements", "positioning", "linkedin", "brief"}),
    "board": None,
    "job_detail": frozenset(
        {"overview", "assessment", "tailor", "cover", "prep", "mock", "structured", "raw"}
    ),
    "personality": None,
    "programs": None,
    "help": None,
    "coach_session_view": None,
}


class SurfaceViewIn(BaseModel):
    surface: Surface
    tab: str | None = Field(default=None, max_length=32)


@router.post("/surface-view", status_code=204)
def surface_view(
    body: SurfaceViewIn,
    aid: UUID = Depends(current_account_id),
) -> Response:
    if body.tab is not None:
        allowed = SURFACE_TABS[body.surface]
        if allowed is None or body.tab not in allowed:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown tab for surface {body.surface}: {body.tab}",
            )
    # One event per surface/tab change (the frontend hook dedupes rapid
    # re-renders); 120/hour comfortably covers a heavy browsing session
    # while keeping a stuck effect loop from flooding the table.
    rate_limit.check_keyed("surface_view", str(aid), 120, 3600)
    track(
        "surface_viewed",
        account_id=aid,
        properties={"surface": body.surface, "tab": body.tab},
    )
    return Response(status_code=204)
