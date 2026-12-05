"""Stripe billing — checkout, portal, and the webhook handlers.

Business logic lives here; `api/billing.py` is a thin HTTP shell. Same split as
`services/backup.py` and `services/spend_anomaly.py`.

**Who writes what.** `plan_tier` becomes Stripe-owned: the webhook is the only
thing that writes it. `subscription_status` is standing, moved by dunning, and is
orthogonal — a failed payment is a suspension, not a downgrade.
`billing_exempt` is admin-only and this module must never write it; a comp
account has no Stripe customer at all, which is exactly why comp access could
not be expressed as a `plan_tier` value.

**The three-month pass is a two-phase schedule, not a quarterly plan.** The
Netherlands' Wet van Dam prohibits silent renewal beyond one month — a EUR 69
plan auto-renewing into another three months is very likely unlawful for an
Amsterdam-based trader. So the pass is a subscription *schedule*: one 3-month
phase at the pass price, then rolling monthly at the standard price, cancellable
any time. Lawful, and better product — the buyer gets the commitment discount
without being trapped afterwards, and the relationship continues instead of
hitting a cliff.

**Upgrades apply immediately with proration; downgrades at period end.** The
customer gets what they paid more for straight away, and keeps what they already
paid for until it runs out. Neither direction needs a refund.

Everything no-ops without keys, matching the backup and Resend blocks: unset
`STRIPE_SECRET_KEY` raises `BillingNotConfigured` rather than failing at import.
"""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.account import Account

log = logging.getLogger(__name__)

#: Stripe price id -> our plan_tier. The webhook reads the price off the
#: subscription rather than trusting checkout metadata, because metadata is
#: whatever we set at session creation and the price is what the customer
#: actually bought.
def _price_to_tier() -> dict[str, str]:
    return {
        settings.stripe_price_pro_monthly: "pro_monthly",
        settings.stripe_price_pro_quarterly: "pro_quarterly",
    }


#: Events we act on. Anything else gets a 200 and is dropped — Stripe retries
#: non-2xx, so returning an error for an event we simply do not care about
#: would generate retries forever.
HANDLED_EVENTS = {
    "checkout.session.completed",
    # Delayed payment methods (SEPA debit, bank transfer…): the session
    # completes first with payment_status="unpaid" and one of these follows
    # when the money does or does not arrive.
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "invoice.payment_failed",
}

#: Checkout events that conclude a paid contract.
_CHECKOUT_GRANT_EVENTS = {
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
}
#: Subscription states that entitle the customer to the paid tier.
_SUB_ENTITLED = {"active", "trialing"}
#: Subscription states where payment is overdue: standing is suspended, the
#: tier is left alone (same rule as `invoice.payment_failed`).
_SUB_DELINQUENT = {"past_due", "unpaid"}


def _suspend_for_payment(account: Account) -> None:
    """Dunning suspension. Never downgrades an admin suspension to a
    payment one, which a later payment could then lift."""
    account.subscription_status = "inactive"
    if account.suspension_reason != "admin":
        account.suspension_reason = "payment"


class BillingNotConfigured(RuntimeError):
    """Raised when a Stripe key is missing. The caller turns this into a 503 —
    it is an operator problem, not a user error."""


def configured() -> bool:
    return bool(settings.stripe_secret_key)


def _client():
    """The Stripe SDK, imported lazily.

    Import-time would make the dependency mandatory for the worker and cron,
    which never touch billing, and would break the test suite on a machine
    without the package. Same reasoning as the lazy `sentry_sdk` import in
    `app/observability.py`.
    """
    if not configured():
        raise BillingNotConfigured("STRIPE_SECRET_KEY is not set")
    try:
        import stripe
    except ImportError as e:
        # A missing SDK is an OPERATOR problem, and it must surface as one.
        # Letting ImportError escape meant the webhook's generic handler caught
        # it and answered 400 "Invalid signature" — blaming Stripe's payload for
        # our own broken build, and sending anyone debugging it after the
        # signing secret instead of after the dependency. It cost exactly that
        # detour once (2026-08-23): `stripe` was added to pyproject.toml but
        # uv.lock was never regenerated, so the `--frozen` export shipped
        # without it and the build succeeded anyway.
        raise BillingNotConfigured("stripe SDK is not installed") from e

    stripe.api_key = settings.stripe_secret_key
    return stripe


# ── Customer ────────────────────────────────────────────────────────────────


def ensure_customer(db: Session, account: Account) -> str:
    """Return the account's Stripe customer id, creating one if needed.

    Persisted on our side because it is the only join between a Stripe event and
    an account — events carry the customer id and never ours. Committed
    immediately: losing it after Stripe created the customer would orphan the
    customer and mint a duplicate on the next attempt.
    """
    if account.stripe_customer_id:
        return account.stripe_customer_id

    stripe = _client()
    customer = stripe.Customer.create(
        email=account.email,
        metadata={"account_id": str(account.id)},
    )
    account.stripe_customer_id = customer.id
    db.commit()
    log.info("billing: created stripe customer for account=%s", account.id)
    return customer.id


def _is_missing_resource(exc: Exception) -> bool:
    """True when Stripe says the object simply is not there.

    Duck-typed on ``.code`` rather than catching ``stripe.error.InvalidRequestError``
    so this module keeps its lazy-import contract — see ``_client``.
    """
    return getattr(exc, "code", None) == "resource_missing"


def close_customer(account: Account) -> str:
    """Cancel billing for a departing account and erase its Stripe customer.

    Deleting the customer is one call that does both jobs: Stripe cancels every
    subscription attached to it and emits ``customer.subscription.deleted``,
    which our own webhook then no-ops on because the account row is gone
    (``_account_for_customer`` returns None -> "no-account").

    **Delete the customer, do not merely cancel the subscription.** The customer
    object holds the account's email address, so leaving it behind would make an
    Art. 17 erasure incomplete — the user deleted their account and their email
    would still be sitting in Stripe. Invoices survive regardless; retaining them
    is a tax obligation, not a choice.

    Raises rather than swallowing. The caller must NOT delete the account row if
    this fails: `stripe_customer_id` lives on that row and is the only join back
    to Stripe, so losing it strands a live subscription that keeps charging a
    card with nothing left to reconcile it against. A retryable 503 is strictly
    better than an unbillable ghost.

    Returns a short outcome string for the audit log:
      "no-customer"  — the account never reached checkout (every account today)
      "already-gone" — Stripe has no such customer; nothing to do
      "deleted"      — customer removed, subscriptions cancelled
    """
    customer_id = account.stripe_customer_id
    if not customer_id:
        return "no-customer"

    stripe = _client()
    try:
        stripe.Customer.delete(customer_id)
    except Exception as exc:
        if _is_missing_resource(exc):
            # Already deleted, or created in the other Stripe mode (a sandbox
            # customer id does not resolve against a live key). Either way there
            # is nothing left to cancel, so this is success, not failure.
            log.warning(
                "billing: stripe customer %s not found on close for account=%s",
                customer_id,
                account.id,
            )
            return "already-gone"
        raise

    log.info(
        "billing: deleted stripe customer %s for account=%s", customer_id, account.id
    )
    return "deleted"

# ── Right of withdrawal (art. 6:230o / 6:230oa BW) ───────────────────────────

#: Statutory withdrawal period. 14 days from conclusion of the contract for a
#: services contract — art. 6:230o(1)(a) BW.
WITHDRAWAL_PERIOD_DAYS = 14


def withdrawal_deadline(account: Account) -> datetime | None:
    """When this account's withdrawal period expires, or None if it never began.

    The *statutory* window only. Art. 6:230o(2) extends it by up to twelve months
    where the withdrawal information was never supplied, which is a fact about
    what we sent rather than anything derivable from this row. Anyone in that
    situation is handled by hand.
    """
    if account.subscription_started_at is None:
        return None
    return account.subscription_started_at + timedelta(days=WITHDRAWAL_PERIOD_DAYS)


def withdrawal_open(account: Account, *, now: datetime | None = None) -> bool:
    """Whether the withdrawal function must currently be offered.

    art. 6:230oa(5) requires the function to be available *at all times* during
    the period, so this is the single predicate both the UI and the endpoint
    use — two independent readings of "is it open" would eventually disagree.
    """
    deadline = withdrawal_deadline(account)
    if deadline is None:
        return False
    if account.plan_tier == "free":
        # Nothing to withdraw from: a free account concluded no paid contract,
        # whatever a stale timestamp might say.
        return False
    return (now or datetime.now(UTC)) < deadline


def cancel_subscription_now(account: Account) -> str:
    """Cancel immediately, not at period end — a withdrawal unwinds the contract.

    Distinct from the Customer Portal's cancel, which is `cancel_at_period_end`
    and correct for an ordinary cancellation: there the consumer keeps what they
    paid for. A withdrawal is the opposite — the contract is treated as never
    having bound them, so access ends now and the money goes back.

    Returns a short outcome. Raises `BillingNotConfigured` when Stripe is unset
    so the caller can record the withdrawal and report the failure loudly, rather
    than silently appearing to have cancelled.
    """
    if not account.stripe_subscription_id:
        return "no-subscription"
    stripe = _client()
    try:
        stripe.Subscription.delete(account.stripe_subscription_id)
    except Exception as exc:
        if _is_missing_resource(exc):
            # Already gone — a sandbox id against a live key, or cancelled by
            # hand. Nothing left to cancel is the outcome we wanted.
            return "already-gone"
        raise
    # Standing is left alone: a cancelled (withdrawn) customer is an ordinary
    # free account, same as after `customer.subscription.deleted`. Setting
    # 'inactive' here used to lock them out of the free tier too.
    account.plan_tier = "free"
    account.stripe_subscription_id = None
    return "cancelled"


# ── Checkout ────────────────────────────────────────────────────────────────


def create_checkout_session(
    db: Session,
    account: Account,
    *,
    plan: str,
    immediate_performance_requested: bool,
) -> str:
    """Return a Checkout URL for `plan` ("pro_monthly" | "pro_quarterly").

    `immediate_performance_requested` is the consumer's Art. 8(8) CRD express
    request that we begin supplying during the 14-day withdrawal period. It is
    recorded on the session metadata rather than merely trusted, because it is
    the ONLY thing standing between a pro-rata refund and a full one — see
    `docs/24-legal-research.md` §1.

    The caller must have already refused the request when it is false. This
    function asserts rather than branches: a checkout created without the
    express request is not a degraded checkout, it is a checkout we cannot
    lawfully charge proportionately against.
    """
    if not immediate_performance_requested:
        raise ValueError(
            "create_checkout_session requires the Art. 8(8) express request; "
            "the caller must reject the request before reaching here"
        )
    stripe = _client()
    price = {
        "pro_monthly": settings.stripe_price_pro_monthly,
        "pro_quarterly": settings.stripe_price_pro_quarterly,
    }.get(plan)
    if not price:
        raise BillingNotConfigured(f"no price configured for plan {plan!r}")

    customer_id = ensure_customer(db, account)
    base = settings.base_url.rstrip("/")

    kwargs: dict[str, Any] = {
        "customer": customer_id,
        "mode": "subscription",
        "line_items": [{"price": price, "quantity": 1}],
        "success_url": f"{base}/billing?checkout=success",
        "cancel_url": f"{base}/billing?checkout=cancelled",
        # Read back by the webhook. The tier is still resolved from the PRICE,
        # not from here — this is for debugging and for the audit meta.
        #
        # `immediate_perf_*` is the evidence of the consumer's Art. 8(8) express
        # request, stored against the transaction it relates to rather than in
        # our own tables. Deliberate: `auth_events` has its account link nulled
        # at 90 days by the retention sweep and `events` is anonymised on the
        # same schedule, so neither survives long enough to answer a dispute.
        # Stripe retains session metadata with the payment record, which is
        # exactly the artefact a withdrawal argument is about. If this ever
        # needs to be queryable in-product, that is a table, not a column.
        "metadata": {
            "account_id": str(account.id),
            "plan": plan,
            "immediate_perf_requested": "true",
            "immediate_perf_requested_at": datetime.now(UTC).isoformat(),
        },
        # Wet van Dam again: cancellation must be available the same way the
        # customer signed up. Managed Payments also needs a name and a valid
        # billing address to compute VAT, and collects them itself.
        "billing_address_collection": "auto",
        # Merchant of record. Stripe registers and remits VAT in 80+ countries,
        # which is what makes a EUR-denominated B2C product sellable across the
        # EU without OSS registration and quarterly filings.
        #
        # Set explicitly even though the Dashboard has an "Enable by default"
        # toggle that already applies Managed Payments to every Checkout
        # Session. Redundant today, deliberately: the flag here survives someone
        # turning that default off, and it makes merchant-of-record status
        # auditable in the code rather than in a setting no reader can see.
        #
        # The Dashboard toggle is also per-MODE — enabling it in the sandbox
        # does not enable it live. Both must be on before live checkout works.
        #
        # History worth keeping: the roadmap recorded EU VAT as "dissolved" on
        # the strength of Managed Payments merely existing, when neither the
        # Dashboard toggle nor this parameter had ever been set. Availability is
        # not adoption.
        #
        # Requires: Managed Payments enabled + ToS accepted on the account, and
        # an eligible product tax code (`txcd_10105001`, AIaaS cloud/personal).
        # Without those Stripe rejects the session rather than silently falling
        # back — the correct failure, since a silent fallback would mean selling
        # across the EU with nobody remitting the VAT.
        #
        # Nothing needs removing from the kwargs above: Stripe forbids
        # `automatic_tax`, `tax_id_collection`, `payment_method_types`,
        # `customer_update`, `shipping_*`, `invoice_creation` and the Connect
        # fields under Managed Payments, and we set none of them.
        "managed_payments": {"enabled": True},
    }

    if plan == "pro_quarterly":
        # Marked so the webhook knows to attach the two-phase schedule once the
        # subscription exists — Checkout cannot create a schedule directly.
        kwargs["subscription_data"] = {
            "metadata": {"account_id": str(account.id), "plan": plan},
        }

    session = stripe.checkout.Session.create(**kwargs)
    return session.url


def attach_quarterly_schedule(subscription_id: str) -> str | None:
    """Convert a freshly-bought pass into a two-phase schedule.

    Checkout creates a plain subscription, and a plain subscription on the
    quarterly price would renew as another three-month term — the thing Wet van
    Dam prohibits. So immediately after purchase the subscription is wrapped in
    a schedule:

      phase 0  the 3-month term just paid for      (pass price, 1 iteration)
      phase 1  rolling monthly                     (monthly price, 1 iteration)
      end_behavior=release  -> the schedule lets go and the subscription simply
                              continues monthly, cancellable at any time

    `release` rather than `cancel` is the whole point: cancelling would end the
    relationship at month four, whereas releasing leaves an ordinary monthly
    subscription behind. Renewal is then by one month at a time, which is what
    the law allows and what the pricing copy promises.

    Idempotent by necessity — Stripe retries `checkout.session.completed`, and
    creating a second schedule for the same subscription raises. The existing
    schedule is detected and returned instead.
    """
    stripe = _client()

    try:
        schedule = stripe.SubscriptionSchedule.create(from_subscription=subscription_id)
    except Exception as exc:  # already scheduled, or the sub is gone
        # `from_subscription` fails if a schedule exists. That is the retry
        # path, not an error: find it and treat the work as already done.
        existing = stripe.SubscriptionSchedule.list(limit=1, scheduled=False)
        for s in existing.get("data", []):
            if s.get("subscription") == subscription_id:
                log.info("billing: schedule already attached to %s", subscription_id)
                return s["id"]
        # ERROR, not WARNING (raised 2026-08-26). Without the schedule the
        # customer sits on a plain quarterly subscription that renews as another
        # three-month term — precisely what Wet van Dam prohibits and what this
        # function exists to prevent. The subscription is live and paid, so the
        # outcome is not a broken checkout but an unlawful one, and it is
        # invisible unless someone reads the logs. Sentry picks ERROR up once
        # alert rules exist.
        log.error(
            "billing: QUARTERLY SCHEDULE NOT ATTACHED to %s — this subscription will "
            "auto-renew as another 3-month term unless fixed by hand: %s",
            subscription_id,
            exc,
        )
        return None

    current = schedule["phases"][0]
    stripe.SubscriptionSchedule.modify(
        schedule["id"],
        end_behavior="release",
        phases=[
            {
                # Phase 0 must be restated verbatim — an update unsets any
                # previously-set parameter that is not passed back.
                "items": [
                    {
                        "price": current["items"][0]["price"],
                        "quantity": current["items"][0].get("quantity", 1),
                    }
                ],
                "start_date": current["start_date"],
                "end_date": current["end_date"],
            },
            {
                "items": [{"price": settings.stripe_price_pro_monthly, "quantity": 1}],
                "iterations": 1,
                # No proration on the transition: the customer is moving from a
                # term they fully consumed to a fresh monthly one. Crediting
                # unused time would be crediting time that was used.
                "proration_behavior": "none",
            },
        ],
    )
    log.info("billing: attached quarterly schedule to %s", subscription_id)
    return schedule["id"]


def create_portal_session(db: Session, account: Account) -> str:
    """Return a Customer Portal URL — cancel, update card, download invoices.

    Not a convenience. Dutch consumer law requires cancellation to be available
    in the same manner as sign-up, and sign-up here is online.
    """
    stripe = _client()
    customer_id = ensure_customer(db, account)
    base = settings.base_url.rstrip("/")
    session = stripe.billing_portal.Session.create(
        customer=customer_id,
        return_url=f"{base}/settings#settings-billing",
    )
    return session.url


# ── Webhook ─────────────────────────────────────────────────────────────────


def verify_event(payload: bytes, signature: str) -> dict:
    """Verify Stripe's signature and return the parsed event.

    The signature is the ONLY thing authenticating this route — it carries no
    session cookie, and IP filtering is not viable because Stripe retries from a
    rotating set of addresses. Raises on a bad signature; the caller returns 400.
    """
    if not settings.stripe_webhook_secret:
        raise BillingNotConfigured("STRIPE_WEBHOOK_SECRET is not set")
    stripe = _client()

    # Verify with the SDK, then hand back a PLAIN DICT parsed from the raw
    # bytes we already hold.
    #
    # `construct_event` returns a `stripe.Event`, not a dict, and StripeObject
    # deliberately refuses `.get()` — it raises AttributeError telling you to
    # call `.to_dict()`. Every handler below is written against dicts, so
    # returning the SDK object made the first real webhook 500 in production
    # (2026-08-23) while every unit test passed, because the fixtures were
    # dicts and encoded the assumption rather than the SDK's behaviour.
    #
    # `to_dict()` is shallow and `to_dict_recursive` is private, so neither is
    # a safe fix for nested reads like `data.object.items.data[].price.id`.
    # Parsing the payload sidesteps the object model entirely and yields
    # exactly what Stripe sent, all the way down.
    #
    # Order matters: parse only AFTER construct_event has verified the
    # signature. Parsing first would mean acting on unverified input.
    stripe.Webhook.construct_event(payload, signature, settings.stripe_webhook_secret)
    return json.loads(payload)


def _account_for_customer(db: Session, customer_id: str | None) -> Account | None:
    if not customer_id:
        return None
    return db.execute(
        select(Account).where(Account.stripe_customer_id == customer_id)
    ).scalar_one_or_none()


def _tier_from_subscription(sub: dict) -> str | None:
    """Resolve plan_tier from the subscription's price, not from metadata.

    Metadata is whatever we wrote at checkout; the price is what the customer is
    actually being billed for. When the pass rolls from its 3-month phase to
    monthly, the price changes and the tier follows automatically — no extra
    event handling, no scheduled job.
    """
    items = (sub.get("items") or {}).get("data") or []
    mapping = _price_to_tier()
    for item in items:
        price_id = ((item.get("price") or {}).get("id")) or ""
        if price_id in mapping:
            return mapping[price_id]
    return None


def apply_event(db: Session, event: dict) -> str:
    """Apply one verified Stripe event. Returns a short outcome for logging.

    The caller owns the transaction — this only mutates and calls `db.add`, so
    the idempotency marker, the entitlement write and the audit row all commit
    together or roll back together.
    """
    etype = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}

    if etype == "invoice.payment_failed":
        account = _account_for_customer(db, obj.get("customer"))
        if account is None:
            return "no-account"
        # Standing, not entitlement. Dunning suspends; it does not downgrade.
        # `require_good_standing` already gates 21 LLM endpoints on this, so the
        # suspension needs no new mechanism.
        _suspend_for_payment(account)

        # Best-effort, and outside the entitlement change on purpose: a mail
        # provider outage must not roll back the suspension, and must not make
        # Stripe retry an event we already applied correctly.
        try:
            from app.services import mailer

            mailer.send_payment_failed_notice(
                to=account.email, language=account.interface_language or "en"
            )
        except Exception:
            log.exception("billing: payment-failed notice not sent to account=%s", account.id)

        return f"suspended account={account.id}"

    if etype == "checkout.session.async_payment_failed":
        # Nothing to undo: the matching `checkout.session.completed` arrived
        # with payment_status="unpaid" and was not granted (see below).
        log.info("billing: async checkout payment failed customer=%s", obj.get("customer"))
        return "async-payment-failed"

    is_checkout = etype in _CHECKOUT_GRANT_EVENTS
    if is_checkout or etype == "customer.subscription.updated":
        account = _account_for_customer(db, obj.get("customer"))
        if account is None:
            return "no-account"

        # ── Has this actually been paid for? ────────────────────────────────
        # Until 2026-11 both branches granted the tier unconditionally. Two
        # holes followed (pre-launch audit #7):
        #   * a failed renewal sends `invoice.payment_failed` (suspends) AND
        #     `customer.subscription.updated` with status `past_due`; Stripe
        #     does not order events, so the second re-activated the account
        #     and dunning was undone;
        #   * a delayed payment method completes checkout unpaid, and the
        #     account got Pro before any money moved.
        if is_checkout:
            payment_status = obj.get("payment_status")
            if payment_status not in {"paid", "no_payment_required"}:
                return f"checkout-not-paid={payment_status!r}"
        else:
            sub_status = obj.get("status")
            if sub_status in _SUB_DELINQUENT:
                _suspend_for_payment(account)
                return f"suspended account={account.id} sub_status={sub_status}"
            if sub_status not in _SUB_ENTITLED:
                # incomplete / incomplete_expired / canceled / paused / absent.
                # No entitlement to grant; `customer.subscription.deleted`
                # handles the downgrade when a subscription really ends.
                return f"ignored sub_status={sub_status!r}"

        sub_id = obj.get("subscription") if is_checkout else obj.get("id")
        if sub_id:
            account.stripe_subscription_id = sub_id

        # On checkout.session.completed the session carries no line items, so
        # the tier comes from metadata; on subscription.updated it comes from
        # the price, which is authoritative.
        tier = _tier_from_subscription(obj) or (obj.get("metadata") or {}).get("plan")
        if tier not in {"pro_monthly", "pro_quarterly", "pro_annual"}:
            # A customer has paid and we cannot tell what for — almost always a
            # price id in Stripe that is not in the two STRIPE_PRICE_* env vars.
            # The overwhelmingly likely cause is a live cutover: live prices are
            # new objects, so a stale or unset env var lands every real purchase
            # here. Until 2026-08-25 this returned quietly at INFO, which meant
            # a paying customer sat on `free` with nothing surfacing it.
            #
            # Deliberately not an exception: raising would 500 the webhook and
            # make Stripe retry forever against a misconfiguration retries
            # cannot fix, and would roll back the idempotency marker. Log at
            # ERROR (so Sentry captures it once alert rules exist) and let the
            # event be marked handled.
            log.error(
                "billing: PAID BUT UNMAPPED — account=%s customer=%s tier=%r event=%s. "
                "Check STRIPE_PRICE_PRO_MONTHLY / STRIPE_PRICE_PRO_QUARTERLY against "
                "the price ids in the active Stripe mode.",
                getattr(account, "id", None),
                obj.get("customer"),
                tier,
                event.get("id"),
            )
            return f"unmapped-tier={tier!r}"

        # A cancelled-at-period-end subscription is still ACTIVE until it ends.
        # Downgrading here would take away time the customer already paid for;
        # `customer.subscription.deleted` fires when it genuinely ends.
        set_tier(db, account, tier, event_id=event.get("id"))
        # A payment lifts only a payment suspension (0269). An admin
        # suspension (abuse, fraud) stays until an admin lifts it; a card
        # change must not undo it.
        if account.suspension_reason != "admin":
            account.subscription_status = "active"
            account.suspension_reason = None

        # The withdrawal period runs 14 days from conclusion of the contract
        # (art. 6:230o(1)(a) BW), and the function art. 6:230oa requires cannot
        # decide whether to show itself without knowing when that was. Stamped
        # on checkout only: `customer.subscription.updated` fires for card
        # changes, and a new card does not restart a withdrawal window.
        if is_checkout:
            account.subscription_started_at = datetime.now(UTC)

        # A pass bought through Checkout is a plain subscription and would renew
        # as another 3-month term. Wrap it now, before the first renewal can
        # happen. Failure here must not fail the webhook — the entitlement is
        # already correct; the schedule is a follow-up Stripe call that can be
        # retried, and Stripe will redeliver this event anyway if we 500.
        if tier == "pro_quarterly" and is_checkout and sub_id:
            try:
                attach_quarterly_schedule(sub_id)
            except Exception:
                log.exception("billing: schedule attach failed for %s", sub_id)

        # Art. 8(7) CRD: confirm the concluded contract on a durable medium. The
        # rewritten Terms carry the Art. 6(1) information, but CJEU *Content
        # Services* (C-49/11) held a website is not a durable medium — the trader
        # can edit it, so the consumer cannot possess and reproduce it unchanged.
        # Only something delivered to them counts.
        #
        # `checkout.session.completed` ONLY. `customer.subscription.updated` fires
        # for card changes and metadata edits, and confirming a contract that was
        # not just concluded is both wrong and spam.
        #
        # Best-effort, like the payment-failed notice: a mail outage must not roll
        # back a correct entitlement, and must not make Stripe retry an event we
        # applied properly. But logged at ERROR rather than swallowed, because a
        # silent failure here leaves the consumer without the Art. 6(1)
        # information on a durable medium — one of the two conditions in
        # Art. 14(4)(a) that turn a withdrawal into a FULL refund.
        if is_checkout:
            try:
                from app.services import mailer

                mailer.send_purchase_confirmation(
                    to=account.email,
                    plan=tier,
                    language=account.interface_language or "en",
                )
            except Exception:
                log.error(
                    "billing: CONTRACT CONFIRMATION NOT SENT to account=%s (%s). The "
                    "Art. 6(1) information has not reached the consumer on a durable "
                    "medium; a withdrawal within 14 days would be refunded in full. "
                    "Send it by hand.",
                    account.id,
                    tier,
                    exc_info=True,
                )

        return f"tier={tier} account={account.id}"

    if etype == "customer.subscription.deleted":
        account = _account_for_customer(db, obj.get("customer"))
        if account is None:
            return "no-account"
        set_tier(db, account, "free", event_id=event.get("id"))
        account.stripe_subscription_id = None
        return f"downgraded account={account.id}"

    return "ignored"


def set_tier(db: Session, account: Account, tier: str, *, event_id: str | None) -> None:
    """Write `plan_tier` and audit it. The only path Stripe uses to change it.

    **Never touches `billing_exempt`.** A comp account has no Stripe customer, so
    it should never reach here at all — but if one ever did, its exemption
    survives, because entitlement resolution short-circuits on the flag before
    it ever looks at the tier.
    """
    if account.plan_tier == tier:
        return

    from app.models.auth_event import AuthEvent

    db.add(
        AuthEvent(
            account_id=account.id,
            event_type="plan_tier_changed",
            meta={
                "from": account.plan_tier,
                "to": tier,
                "by": "stripe",
                "stripe_event_id": event_id,
            },
        )
    )
    account.plan_tier = tier


def record_event_once(db: Session, event: dict) -> bool:
    """Claim this event id. False means it was already handled.

    `ON CONFLICT DO NOTHING` in one statement, so two concurrent deliveries of
    the same event cannot both win. Shares the caller's transaction on purpose —
    see the note in `models/stripe_event.py`: committing the marker separately
    from the work loses the event whenever the work fails, because the marker
    survives and Stripe's retry is then skipped as a duplicate.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.models.stripe_event import StripeEvent

    stmt = (
        pg_insert(StripeEvent)
        .values(id=event.get("id"), event_type=event.get("type", ""))
        .on_conflict_do_nothing(index_elements=["id"])
        # RETURNING, not rowcount. `rowcount` is not dependable for
        # INSERT ... ON CONFLICT DO NOTHING — it can come back -1, and `-1 > 0`
        # is False, so EVERY event read as a duplicate. Worse, that made the
        # function return early before committing, so nothing was ever written
        # and the table stayed empty: every event was simultaneously brand new
        # and permanently "already handled". Nothing errored; entitlements just
        # silently never applied (2026-08-23).
        #
        # With ON CONFLICT DO NOTHING, RETURNING emits a row only when the
        # insert actually happened. Presence or absence is unambiguous and does
        # not depend on driver rowcount semantics.
        .returning(StripeEvent.id)
    )
    return db.execute(stmt).scalar_one_or_none() is not None


def sweep_old_events(db: Session, *, days: int = 30) -> int:
    """Delete idempotency rows older than `days`. Called from cron.run_maintenance.

    Stripe abandons retries after roughly three days, so a month-old row can
    never be consulted again. Unbounded growth in a table nobody reads is the
    only thing this prevents.
    """
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import delete

    from app.models.stripe_event import StripeEvent

    cutoff = datetime.now(UTC) - timedelta(days=days)
    return db.execute(
        delete(StripeEvent).where(StripeEvent.received_at < cutoff)
    ).rowcount


def account_by_id(db: Session, account_id: UUID) -> Account | None:
    return db.get(Account, account_id)
