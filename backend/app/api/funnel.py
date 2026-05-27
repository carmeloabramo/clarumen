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

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.api.deps import current_account_id
from app.services import rate_limit
from app.services.analytics import track

router = APIRouter(prefix="/funnel", tags=["funnel"])

# Plan enum — keeps the property values controlled so the cohort report
# doesn't fan out across typos like "pro-monthly" / "pro_monthly" /
# "promonthly". Source of truth: docs/14-pricing.md.
UpgradePlan = Literal["pro_monthly", "pro_annual"]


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
