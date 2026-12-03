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
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import account_in_good_standing
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.models.withdrawal import WithdrawalRequest
from app.services import billing, mailer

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


class WithdrawalEligibility(BaseModel):
    """Whether the art. 6:230oa function must currently be offered, and the
    prefill for its three required fields."""

    open: bool
    deadline: str | None = None
    plan_tier: str | None = None
    contract_started_at: str | None = None
    suggested_name: str | None = None
    suggested_email: str | None = None


@router.get("/withdrawal", response_model=WithdrawalEligibility)
def withdrawal_eligibility(
    account: Account = Depends(account_in_good_standing),
) -> WithdrawalEligibility:
    """Drives the withdrawal function's visibility.

    Deliberately a separate call from `/accounts/me` rather than a field on it:
    art. 6:230oa(5) requires the function to be available at all times during the
    period, and a stale cached account payload is exactly how a control silently
    stops being available.
    """
    if not billing.withdrawal_open(account):
        return WithdrawalEligibility(open=False)
    deadline = billing.withdrawal_deadline(account)
    return WithdrawalEligibility(
        open=True,
        deadline=deadline.isoformat() if deadline else None,
        plan_tier=account.plan_tier,
        contract_started_at=(
            account.subscription_started_at.isoformat()
            if account.subscription_started_at
            else None
        ),
        suggested_name=account.name or None,
        suggested_email=account.email,
    )


class WithdrawBody(BaseModel):
    # art. 6:230oa(2)(a)-(c): the function must let the consumer give or confirm
    # their name, the data identifying the contract, and the electronic means by
    # which we will confirm. The contract is identified server-side from the
    # account — letting the client nominate which contract it is withdrawing from
    # would be an authorisation hole, not a convenience.
    consumer_name: str = Field(..., min_length=1, max_length=200)
    confirm_email: EmailStr
    # art. 6:230oa(3): a separate, unambiguous confirmation step. Sending the
    # declaration and confirming it are two acts, and the API mirrors that rather
    # than treating one POST as both.
    confirmed: bool = Field(...)


@router.post("/withdraw", status_code=201)
def withdraw(
    body: WithdrawBody,
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> dict:
    """Record a withdrawal, cancel the subscription, and confirm receipt.

    Ordering is deliberate. The row is written and committed FIRST, before any
    Stripe call or email: it is the evidence that the declaration was made and
    when, and art. 6:230oa(5) deems the right exercised on submission. A
    cancellation that fails must not lose the fact that the consumer withdrew.
    """
    if not body.confirmed:
        raise HTTPException(
            status_code=422, detail="The withdrawal must be confirmed before it is submitted."
        )
    if not billing.withdrawal_open(account):
        # Either they never bought, or the 14 days have passed. Note art.
        # 6:230o(2) can extend the period to twelve months where the withdrawal
        # information was never supplied — that case is handled by hand, because
        # it turns on what we sent rather than on anything this row knows.
        raise HTTPException(
            status_code=409,
            detail="The withdrawal period for this account is not open.",
        )

    submitted_at = datetime.now(UTC)
    row = WithdrawalRequest(
        account_id=account.id,
        account_email=account.email,
        consumer_name=body.consumer_name.strip(),
        plan_tier=account.plan_tier,
        contract_started_at=account.subscription_started_at,
        confirm_email=str(body.confirm_email),
        submitted_at=submitted_at,
        stripe_subscription_id=account.stripe_subscription_id,
    )
    db.add(row)
    db.commit()

    # Cancel next, before the receipt: the receipt tells the consumer the
    # subscription has been cancelled, and it should not say so before it has.
    try:
        billing.cancel_subscription_now(account)
        row.cancelled_at = datetime.now(UTC)
        db.commit()
    except Exception:
        log.error(
            "withdrawal %s recorded but subscription %s NOT cancelled — cancel it by hand",
            row.id,
            account.stripe_subscription_id,
            exc_info=True,
        )

    # art. 6:230oa(4): confirm receipt without delay, on a durable medium,
    # restating the content of the declaration and the date and time.
    try:
        mailer.send_withdrawal_receipt(
            to=str(body.confirm_email),
            consumer_name=row.consumer_name,
            contract=f"{row.plan_tier} (started {row.contract_started_at:%Y-%m-%d})"
            if row.contract_started_at
            else row.plan_tier,
            submitted_at=submitted_at.strftime("%Y-%m-%d %H:%M UTC"),
            language=account.interface_language or "en",
        )
        row.receipt_sent_at = datetime.now(UTC)
        db.commit()
    except Exception:
        log.error(
            "withdrawal %s recorded but RECEIPT NOT SENT to %s — art. 6:230oa(4) requires "
            "confirmation without delay on a durable medium. Send it by hand.",
            row.id,
            body.confirm_email,
            exc_info=True,
        )

    return {"ok": True, "submitted_at": submitted_at.isoformat()}


@router.post("/portal")
def create_portal(
    account: Account = Depends(account_in_good_standing),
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
