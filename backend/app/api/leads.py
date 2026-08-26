"""Public segment-lead capture for the /for-coaches + /for-companies pages.

Unauthenticated POST. Same two-bucket (IP + email) rate-limit pattern as
`/auth/request` to blunt spam, plus a honeypot field. The lead row is the
source of truth; the founder email is best-effort so a Resend outage can't
lose a lead.
"""
import logging
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.services import leads, mailer, rate_limit

log = logging.getLogger(__name__)

router = APIRouter(tags=["leads"])


class RequestAccessBody(BaseModel):
    # Required for every segment except 'waitlist' — see the validator below.
    # The homepage waitlist form is deliberately email-only (lowest friction
    # for a hero/nav CTA); the other three segments keep the existing
    # name-required behaviour.
    name: str | None = Field(default=None, max_length=200)
    email: EmailStr
    segment: Literal["coach", "company", "contact", "waitlist"]
    message: str | None = Field(default=None, max_length=2000)
    source_page: str | None = Field(default=None, max_length=80)
    # Honeypot: a real user never sees or fills this. A bot that auto-fills
    # every field will, so a non-empty value is silently dropped as spam.
    company_website: str = ""
    # UI language, for the acknowledgement below. The submitter is
    # unauthenticated, so there is no account row to read it from — the frontend
    # sends whatever i18next resolved. Not persisted: it is used once, and a
    # column would need a migration for a value that only matters for seconds.
    language: str | None = Field(default=None, max_length=5)

    @model_validator(mode="after")
    def _name_required_unless_waitlist(self) -> "RequestAccessBody":
        if self.segment != "waitlist" and not (self.name or "").strip():
            raise ValueError("name is required for this segment")
        return self


@router.post("/leads/request-access", status_code=201)
def request_access(
    body: RequestAccessBody,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    # Honeypot — pretend success so a bot gets no signal, but write nothing.
    if body.company_website.strip():
        log.info("access-request honeypot tripped (segment=%s)", body.segment)
        return {"ok": True}

    # Spam guard: cap per-IP and per-email like the magic-link endpoint.
    rate_limit.check_keyed(
        "lead_ip",
        rate_limit.client_ip(request),
        max_calls=20,
        window_seconds=3600,
        detail="Too many requests from your network — please try again in an hour.",
    )
    rate_limit.check_keyed(
        "lead_email",
        str(body.email).lower(),
        max_calls=5,
        window_seconds=3600,
        detail="We already have your request — we'll be in touch.",
    )

    row = leads.create_access_request(
        db,
        name=body.name,
        email=str(body.email),
        segment=body.segment,
        message=body.message,
        source_page=body.source_page,
    )
    db.commit()

    # Best-effort founder notification — the row above is the source of truth,
    # so a mail failure must not fail the request or lose the lead.
    try:
        mailer.send_access_request_notification(
            name=row.name,
            email=row.email,
            segment=row.segment,
            message=row.message,
            source_page=row.source_page,
        )
    except Exception:  # pragma: no cover — notification is non-critical
        log.warning("access-request notification email failed", exc_info=True)

    # Acknowledge receipt to the SUBMITTER. Required by Annex I(A) instruction 3
    # of the Consumer Rights Directive: we offer electronic submission of a
    # withdrawal on our website — Terms and Privacy both point here — so we owe
    # "an acknowledgement of receipt ... on a durable medium ... without delay".
    #
    # Scoped to the contact segment because that is the route the Terms and the
    # privacy policy actually name. The other three are marketing lead capture,
    # where no such obligation arises. If a withdrawal ever arrives through one
    # of those, widen this rather than arguing about it.
    #
    # ERROR, not WARNING, unlike the founder notification above: that one losing
    # a lead is a business annoyance, whereas this one failing silently is a
    # compliance gap on a statutory clock.
    if body.segment == "contact":
        try:
            mailer.send_contact_acknowledgement(
                to=str(body.email), language=body.language or "en"
            )
        except Exception:
            log.error(
                "contact acknowledgement NOT sent to %s — if this was a withdrawal or a "
                "data-subject request, receipt is unacknowledged and the clock is running. "
                "Send it by hand.",
                str(body.email),
                exc_info=True,
            )

    return {"ok": True}
