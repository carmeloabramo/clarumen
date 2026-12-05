"""Shared FastAPI dependencies."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.account import Account

if TYPE_CHECKING:  # pragma: no cover
    from app.services.quotas import QuotaExceeded
from app.models.auth_session import AuthSession
from app.services.session import COOKIE_NAME, decode_session

# Idle timeout: a session unused for this duration is treated as expired.
# 14 days is shorter than the 30-day cookie max-age — the cookie may still
# round-trip but the server-side row enforces a tighter window.
_IDLE_TIMEOUT = timedelta(days=14)

# Debounce last_seen_at writes: an authenticated request within this
# window of the last touch does not re-write the column. Reduces write
# contention on the auth_sessions row from every authenticated request
# down to roughly one write per minute per session.
_LAST_SEEN_DEBOUNCE = timedelta(seconds=60)


def _resolve_session(token: str, db: Session) -> AuthSession | None:
    """Decode the cookie, look up the auth_sessions row, validate it.

    Returns None when the cookie is invalid, the row is missing, the row
    is revoked, or the session has been idle past ``_IDLE_TIMEOUT``.
    Callers raise 401 on None.

    Side effects:
      - Bumps ``last_seen_at = now()`` on every resolve that crosses the
        ``_LAST_SEEN_DEBOUNCE`` window. Debounced to once per minute per
        session so the auth_sessions row doesn't churn on every read
        endpoint.
      - Marks an idle-timed-out row ``revoked_at = now()`` before
        rejecting it. Without this the row just sat there forever with
        ``revoked_at IS NULL`` — functionally unusable (this function
        already 401s it) but still showing up as "active" in
        `GET /auth/sessions` (Settings → Active sessions), which only
        filters on ``revoked_at IS NULL``. A session idle past 14 days
        only gets swept here if someone tries to use its cookie again;
        `api/auth.py::list_sessions` does a proactive bulk sweep on every
        listing so genuinely abandoned sessions (nobody ever retries
        them) don't linger in the UI either.
    """
    sid_raw = decode_session(token)
    if not sid_raw:
        return None
    try:
        sid = UUID(sid_raw)
    except ValueError:
        return None
    row = db.get(AuthSession, sid)
    if row is None:
        return None
    if row.revoked_at is not None:
        return None

    now = datetime.now(UTC)
    if (now - row.last_seen_at) > _IDLE_TIMEOUT:
        row.revoked_at = now
        db.commit()
        return None

    # Debounced last_seen_at touch. Committed on its own — NOT left to the
    # end of the request. get_db() never commits (it only yields + closes),
    # so a bare flush() here was rolled back on session close for every
    # read-only endpoint. That silently froze the idle window at the
    # session's last *write*, turning the documented sliding 14-day idle
    # timeout into "14 days since your last write action". Committing the
    # bump in isolation is correct: "this session was seen at <now>" is true
    # regardless of whether the rest of the request later fails. Debounced to
    # once per minute per session, so this is ~1 commit/min/session, not
    # per-request churn.
    if (now - row.last_seen_at) > _LAST_SEEN_DEBOUNCE:
        row.last_seen_at = now
        db.commit()

    return row


def current_account_id(
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> UUID:
    """Resolve the ja_session cookie to an account_id.

    Post-Bucket-B (PR 7): cookie carries a signed ``session_id`` (uuid)
    rather than ``account_id`` directly. Lookup goes
    cookie → session_id → auth_sessions row → account_id, with
    revocation + idle-timeout checks at the session layer.
    """
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    row = _resolve_session(session, db)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return row.account_id


def current_session(
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> AuthSession:
    """Resolve the ja_session cookie to the full ``AuthSession`` row.

    Use when an endpoint needs to know WHICH session this request is
    riding (e.g. ``POST /auth/sessions/revoke-all`` excludes the current
    session from the bulk-revoke). Same auth invariants as
    ``current_account_id``.
    """
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    row = _resolve_session(session, db)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return row


def require_admin(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> UUID:
    a = db.get(Account, aid)
    if not a or not a.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    return aid


def require_admin_account(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Account:
    """Like ``require_admin`` but returns the loaded ``Account``.

    Use when the endpoint needs other Account fields — avoids a second
    ``db.get(Account, aid)`` round-trip.
    """
    a = db.get(Account, aid)
    if not a or not a.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    return a


# Step-up window for destructive / prompt-editing admin routes. Mirrors
# auth.py's _EMAIL_CHANGE_REAUTH_WINDOW: the session must have been
# CREATED (signed in) within this window — last_seen_at doesn't count,
# or a stolen long-lived cookie would keep itself fresh by being used.
_ADMIN_STEPUP_WINDOW = timedelta(hours=1)


def require_recent_admin(
    session_row: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> Account:
    """``require_admin_account`` + step-up re-auth (improvement report P1-1).

    Admin privilege otherwise rides the ordinary 30-day session cookie; one
    stolen admin cookie would allow account deletion and editing the prompt
    templates every tenant's LLM calls execute. Routes that can destroy
    data or poison prompts demand a session younger than
    ``_ADMIN_STEPUP_WINDOW`` — the attacker would need a fresh magic-link
    login, not just the cookie. 403 ``reauth_required`` matches the
    email-change step-up contract.
    """
    a = db.get(Account, session_row.account_id)
    if not a or not a.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    if datetime.now(UTC) - session_row.created_at > _ADMIN_STEPUP_WINDOW:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="reauth_required")
    return a


def current_account(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Account:
    """Like ``current_account_id`` but returns the loaded ``Account``.

    Use when the endpoint needs Account fields beyond the id (e.g. the
    candidate's ``name`` for a download filename) — avoids a redundant
    ``db.get(Account, aid)`` round-trip when the row is already authenticated.
    Mirrors the ``require_admin`` / ``require_admin_account`` pair.
    """
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found")
    return a


def require_good_standing(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> UUID:
    """Reject accounts that are not in good standing.

    **This is a suspension check, not a paywall** — despite the 402 it returns
    and the name it carried until 2026-08-21 (``require_active_subscription``,
    kept below as an alias).

    ``accounts.subscription_status`` and ``accounts.plan_tier`` answer two
    *different* questions and are deliberately orthogonal:

    * ``subscription_status`` (active | inactive) — **standing**. An
      administrative lever for abuse, fraud, chargeback or non-payment. A paying
      Pro subscriber can be suspended; a free user is normally ``active``.
    * ``plan_tier`` (free | pro_monthly | pro_annual) — **entitlement**. What the
      account is allowed to do. Enforced by quotas (``services/quotas.py``), and
      eventually written by the payment provider.

    So ``active`` + ``free`` is the correct, expected state for a new signup —
    good standing, limited entitlements. It is not a contradiction.

    Scope is deliberate: this guards the ~21 POST endpoints that trigger LLM
    spend. **No GET is gated by it**, so a suspended account can still read,
    browse and export its data — which keeps GDPR Art. 15 / 20 working during a
    suspension.

    What it is *not*: a free-vs-paid boundary. Because the default is ``active``,
    every free account passes all 21 of these gates — by design. The paywall is a
    **separate, parallel** mechanism: ``quotas.reserve_quota``, wired 2026-08-21
    at the four metered actions (job add, tailoring, coach synthesis, CV import)
    and guarded by ``tests/test_quota_wiring.py``.

    So a request can fail here (suspended) or there (out of quota), and the two
    are independent. Both surface as 402, which is why the quota path carries a
    ``code`` — see ``_quota_detail`` below.
    """
    a = db.get(Account, aid)
    if not a or a.subscription_status != "active":
        # 402 is a slight misfit for a suspension (403 would be truer), but it
        # is the established client contract — the SPA maps it to the
        # "subscription inactive" banner. Left unchanged deliberately.
        raise HTTPException(status_code=402, detail="Account is not in good standing")
    return aid


def _quota_detail(e: "QuotaExceeded") -> dict:
    """Structured 402 body for a free-tier quota trip.

    Two very different conditions return 402: an account not in good standing
    (a suspension) and a free-tier limit (an upgrade prompt). They need
    different UI, so the quota case carries a ``code`` the client can branch on
    rather than forcing it to string-match ``detail``. Mirrors the
    ``{code, message}`` shape ``coachErrors.ts`` already consumes.

    ``kind``/``used``/``limit`` let the client name the specific wall ("10 job
    adds this month") instead of a generic upsell.
    """
    return {
        "code": "quota_exceeded",
        "kind": e.kind,
        "used": e.used,
        "limit": e.limit,
        "message": "Upgrade required",
    }


def account_in_good_standing(
    account: Account = Depends(current_account),
) -> Account:
    """``require_good_standing``, but returns the loaded ``Account``.

    Used by the quota-metered endpoints, which need ``plan_tier`` to call
    ``quotas.reserve_quota``. Reuses ``current_account``'s already-loaded row
    rather than issuing a second ``db.get`` — the quota helper deliberately
    takes ``plan_tier`` as an argument so the caller owns freshness.

    Identical check and identical 402 to ``require_good_standing``; only the
    return type differs.
    """
    if account.subscription_status != "active":
        raise HTTPException(status_code=402, detail="Account is not in good standing")
    return account


def require_practitioner(
    account: Account = Depends(account_in_good_standing),
) -> Account:
    """The caller is a human career coach (``accounts.is_practitioner``, set
    by an admin) in good standing. Gates the whole ``/practice`` surface.

    403 with a stable code rather than 404: the frontend uses it to send a
    non-coach who typed the URL back to Home, and the existence of the coach
    surface is public anyway (it is on the marketing page).
    """
    if not account.is_practitioner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "practitioner_required",
                "message": "This area is for career coaches.",
            },
        )
    return account


def client_access(scope: str | None = None):
    """Dependency factory: the ONE gate for coach-side reads of client data.

    ``Depends(client_access("strategy"))`` resolves the ``link_id`` path
    parameter to an active link owned by the calling coach on which the
    client has switched that scope on, and returns the link (its
    ``client_account_id`` is the account to read). Every other case — no such
    link, someone else's, not accepted, revoked, scope off — is the same 404.

    Coach-side endpoints must take their client account id from this
    dependency and nowhere else; ``tests/api/test_practice_access.py`` pins
    that every such route uses it.
    """
    # Imported here: services.practice imports models, and deps is imported
    # by nearly every router — keep the module import graph shallow.
    from app.models.practitioner_link import SCOPE_COLUMNS, PractitionerLink
    from app.services import practice

    if scope is not None and scope not in SCOPE_COLUMNS:
        raise ValueError(f"unknown share scope: {scope!r}")

    def _dep(
        link_id: UUID,
        me: Account = Depends(require_practitioner),
        db: Session = Depends(get_db),
    ) -> PractitionerLink:
        try:
            return practice.resolve_client_access(db, me.id, link_id, scope)
        except practice.PracticeError as e:
            raise HTTPException(status_code=404, detail="Client not found") from e

    return _dep


#: Back-compat alias. The old name implied a paywall this check never was; kept
#: so any out-of-tree caller keeps working. Prefer ``require_good_standing``.
require_active_subscription = require_good_standing


#: The paid-tier gate, wired 2026-08-22 at the eight endpoints
#: docs/14-pricing.md has always listed as "Paywalled entirely" but which were
#: in fact free and unlimited — `require_plan` had zero call sites until now.
#:
#: Note what this means today: migration 0196 demoted every `pro_monthly` row to
#: `free` + `billing_exempt`, because with no payment integration no account can
#: legitimately hold a paid tier. So this currently admits ONLY comp accounts —
#: which is correct. There are no paying customers to admit.
# pro_quarterly is the EUR 69 three-month pass (0197). pro_annual stays
# listed although it is no longer sold — retiring a plan means not
# offering it, not locking out anyone who already holds it.
PAID_TIERS: tuple[str, ...] = ("pro_monthly", "pro_quarterly", "pro_annual")


def has_plan(account: Account, *tiers: str) -> bool:
    """The check behind ``require_plan``, for an endpoint that gates only
    some requests (comp accounts pass every tier check)."""
    return bool(account.billing_exempt) or account.plan_tier in set(tiers)


def require_paid():
    return require_plan(*PAID_TIERS)


def require_plan(*tiers: str):
    """Dependency factory enforcing membership in one of ``*tiers``.

    Phase 2.0 foundation. **Still not wired into any endpoint** (verified
    2026-08-21 — zero call sites).

    Note this does *not* replace ``require_good_standing``: the two are
    orthogonal (standing vs entitlement — see that function's docstring). A
    suspended Pro account should fail the standing check even though its tier
    would pass here.

    In practice the free/paid boundary is better expressed as a **quota** than a
    tier gate — ``quotas.reserve_quota`` counts usage per month, where this only
    asks "which tier". That is the route the four metered actions took (wired
    2026-08-21), which is why this factory still has no callers.

    Keep it for any feature that is genuinely tier-exclusive rather than
    usage-limited. The mock-interview lifetime cap is the one live example, and
    it is hand-rolled in ``api/mock_interview.py`` rather than using this
    factory.

    Values come from ``accounts.plan_tier`` — see docs/14-pricing.md.
    """
    def _dep(account: Account = Depends(current_account)) -> Account:
        # Comp accounts pass every tier gate (inside has_plan). Same
        # reasoning as quotas.is_free: one place, so a new gate cannot
        # forget it.
        if not has_plan(account, *tiers):
            # Fixed user-facing copy. Internal tier names stay out of the
            # client response; the API client maps the 402 to its own CTA copy.
            raise HTTPException(status_code=402, detail="Upgrade required")
        return account

    return _dep
