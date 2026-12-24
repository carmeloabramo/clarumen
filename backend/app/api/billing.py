"""Billing routes — checkout, customer portal, Stripe webhook.

A thin HTTP shell over `services/billing.py`; the Stripe logic lives there.

Two of these routes are authenticated in the usual way. **The webhook is not, and
cannot be** — Stripe posts server-to-server with no session cookie. Its only
authentication is the signature on the payload, which is why the secret is
mandatory and why the route fails closed without it.

Deliberately NOT rate-limited. Stripe retries in bursts from a rotating IP set,
and `rate_limit.client_ip()` would key on the Cloudflare/Render proxy in front of
us — so a limiter would either throttle legitimate retries or do nothing at all.
Signature verification is the gate.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import account_in_good_standing, current_account
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.services import billing

log = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["billing"])


class CheckoutBody(BaseModel):
    #: Constrained to the two plans actually sold. `pro_annual` is retired and
    #: `free` is not purchasable, so neither belongs here — a 422 is a better
    #: answer than a Stripe error about a missing price.
    plan: str = Field(..., pattern="^(pro_monthly|pro_quarterly)$")

    #: The consumer's Art. 8(8) CRD express request that supply begin during the
    #: 14-day withdrawal period. REQUIRED, with no default: a missing field must
    #: 422 rather than silently resolve to False and start a checkout we cannot
    #: charge proportionately against. See `docs/24-legal-research.md` §1.
    immediate_performance_requested: bool = Field(...)


@router.post("/checkout")
def create_checkout(
    body: CheckoutBody,
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> dict:
    """Return a Stripe Checkout URL for the SPA to navigate to.

    Returns the URL as JSON rather than a 307 so the client owns the navigation:
    Checkout URLs are single-use, and a redirect response is the kind of thing an
    intermediary might cache.
    """
    if not settings.payments_enabled:
        # Free beta: nothing is for sale, whatever Stripe keys are configured.
        raise HTTPException(status_code=503, detail="Billing is not available yet.")
    if not body.immediate_performance_requested:
        # CJEU Sky Österreich (C-234/25, 2026-07-09) puts a personalised
        # subscription on the "digital service" side of the line, so Art. 16(m)'s
        # waiver is unavailable and the 14-day withdrawal right survives every
        # purchase. Art. 14(3) lets us keep a proportionate amount when the
        # consumer withdraws — but ONLY where they expressly asked us to begin
        # during the period. Without it, Art. 14(4)(a) says they bear no cost at
        # all, so we would refund in full however much of the month they used.
        #
        # Refusing here rather than defaulting to False: the frontend gates the
        # CTA on the same checkbox, and a request arriving without it means the
        # two have drifted, which should be loud.
        raise HTTPException(
            status_code=422,
            detail="Checkout requires the express request to begin service immediately.",
        )
    if account.billing_exempt:
        # A comp account has nothing to buy. Letting one reach Checkout would
        # create a Stripe customer for an account whose entitlement Stripe must
        # never manage — the exact coupling `billing_exempt` exists to avoid.
        raise HTTPException(status_code=409, detail="This account is not billed.")
    try:
        return {
            "url": billing.create_checkout_session(
                db,
                account,
                plan=body.plan,
                immediate_performance_requested=body.immediate_performance_requested,
            )
        }
    except billing.BillingNotConfigured as e:
        log.error("billing: checkout requested but not configured: %s", e)
        raise HTTPException(status_code=503, detail="Billing is not available yet.") from e


@router.post("/portal")
def create_portal(
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> dict:
    """Return a Stripe Customer Portal URL — cancel, change card, get invoices.

    Not a nicety: Dutch consumer law requires cancellation to be available in the
    same manner as sign-up, and sign-up here is online.
    """
    if not account.stripe_customer_id:
        raise HTTPException(status_code=404, detail="No billing account yet.")
    try:
        return {"url": billing.create_portal_session(db, account)}
    except billing.BillingNotConfigured as e:
        raise HTTPException(status_code=503, detail="Billing is not available yet.") from e


@router.post("/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)) -> dict:
    """Receive and apply a Stripe event.

    `async` because it must read the RAW body: signature verification runs over
    the exact bytes Stripe signed, so a parsed Pydantic model would be useless
    here. This is the first raw-body reader in the codebase; none of the three
    middlewares consume the body, so the bytes arrive untouched.

    **The idempotency marker and the work share one transaction.** Claiming the
    event, writing the entitlement and appending the audit row all commit
    together or roll back together. Committing the marker separately would lose
    an event whenever the work failed: the marker would survive, Stripe would
    retry, and the retry would be skipped as a duplicate.

    Returns 200 for anything it does not handle. Stripe retries non-2xx, so an
    error for an event we simply do not care about would retry forever.
    """
    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")

    try:
        event = billing.verify_event(payload, signature)
    except billing.BillingNotConfigured as e:
        log.error("billing: webhook received but not configured: %s", e)
        raise HTTPException(status_code=503, detail="Billing is not configured.") from e
    except Exception as e:
        # Bad or missing signature. 400 and no retry — a forged payload will not
        # become valid on a second attempt.
        log.warning("billing: webhook signature rejected: %s", e)
        raise HTTPException(status_code=400, detail="Invalid signature.") from e

    etype = event.get("type", "")
    if etype not in billing.HANDLED_EVENTS:
        return {"ok": True, "ignored": etype}

    if not billing.record_event_once(db, event):
        # Already applied. Not an error — this is Stripe retrying after a
        # timeout or a deploy, and the correct response is a cheerful 200.
        log.info("billing: duplicate event %s ignored", event.get("id"))
        return {"ok": True, "duplicate": True}

    try:
        outcome = billing.apply_event(db, event)
        db.commit()
    except Exception:
        db.rollback()
        log.exception("billing: handler failed for event %s (%s)", event.get("id"), etype)
        # 500 so Stripe retries. The rollback took the idempotency marker with
        # it, so the retry will process this event properly rather than skipping
        # it as a duplicate.
        raise HTTPException(status_code=500, detail="Handler failed.") from None

    log.info("billing: applied %s -> %s", etype, outcome)
    return {"ok": True}
