import hashlib
import secrets
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        Index("ix_accounts_stripe_customer_id", "stripe_customer_id", unique=True),
        Index("ix_accounts_stripe_subscription_id", "stripe_subscription_id", unique=True),
        CheckConstraint(
            "plan_tier IN ('free', 'pro_monthly', 'pro_quarterly', 'pro_annual')",
            name="ck_accounts_plan_tier",
        ),
        CheckConstraint(
            "suspension_reason IS NULL OR suspension_reason IN ('payment', 'admin')",
            name="ck_accounts_suspension_reason",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    # `name` is a DERIVED, synced full name — set ONLY via compose_full_name() in
    # the two writers (PATCH /accounts/me + the import contact seed). first_name +
    # last_name (0122) are the source of truth; `name` is kept so every reader
    # (CV header, download filename, greeting, nav, admin, export) stays unchanged.
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="", server_default="")
    first_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # Contact details for the CV header (migration 0117). All nullable —
    # populated via Settings, not required to use the app. NULL = not provided.
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    website: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # Interests / hobbies / activities moved to dedicated `interests` table in
    # migration 0131. The `accounts.interests` ARRAY column was dropped — each
    # entry is now a row in `interests` so users can write full sentences
    # without commas colliding with the separator.
    is_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # A human career coach (migration 0203). Set by an admin; unlocks the
    # /practice surface and nothing else — a coach's own account is otherwise
    # an ordinary one. "Practitioner" because "coach" means the AI coach
    # throughout this codebase; see models/practitioner_link.py.
    is_practitioner: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # MCP access (migration 0288): an admin ticks "MCP access" per user in
    # Admin -> Users. Deliberately not derived from plan_tier or billing: who
    # may connect an outside AI is an admin decision (2026-12-11). Only
    # effective while platform_config.mcp_enabled is on. Audited as
    # `mcp_access_changed`.
    mcp_access: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Self-hosting sign-in (migration 0297). Both NULL for magic-link-only
    # accounts. `password_hash` is a services/passwords.py scrypt string;
    # `google_sub` is Google's stable subject id, set on the first Google
    # sign-in that matched this account by verified email.
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    google_sub: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    # A sample account for demos (migration 0207). Created and destroyed only
    # by services/demo.py::reset_demo; opened only from an admin session via
    # /admin/demo. Fenced off from email, analytics, real coach links and
    # outward account changes — see services/demo.py.
    is_demo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    subscription_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default="active"
    )
    #: Why the account is suspended (migration 0269): 'payment' (dunning) or
    #: 'admin'. NULL while active. A Stripe payment lifts only 'payment'.
    suspension_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Phase 2.0 pricing tier foundation (migration 0092). Enum enforced via
    # CHECK constraint at the DB layer. Values: 'free' | 'pro_monthly' |
    # 'pro_annual'. Not yet gating any endpoint — see docs/14-pricing.md.
    #: Stripe's customer id. NULL until the account reaches checkout, which is
    #: most accounts. Unique — two accounts sharing a customer would make every
    #: webhook ambiguous about whose entitlement to write — and indexed, because
    #: it is the webhook's only lookup key: Stripe events carry the customer id,
    #: never our account id. Migration 0198.
    stripe_customer_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: The active subscription, so a tier change can update it without listing
    #: the customer's subscriptions first.
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # When the current paid contract was concluded (migration 0199). The
    # withdrawal period runs 14 days from `de dag waarop de overeenkomst wordt
    # gesloten` (art. 6:230o(1)(a) BW), so the withdrawal function art. 6:230oa
    # requires cannot decide whether to show itself without this. `plan_tier`
    # says what they have and never when it started. NULL for anyone who has
    # never bought.
    subscription_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Comp access: full entitlements, never billed. A THIRD question, not a
    # plan_tier value — plan_tier belongs to Stripe once billing ships, and a
    # comp account has no subscription for Stripe to reconcile against, so a
    # 'comp' tier would be silently reset to 'free'. Admin-writable only;
    # Stripe must never touch this column. Migration 0196.
    billing_exempt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false(), default=False
    )
    plan_tier: Mapped[str] = mapped_column(
        String(16), nullable=False, default="free", server_default="free"
    )
    lifetime_jobs_added: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    lifetime_apps_used: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    lifetime_coach_sessions: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Free coach conversation, capped for the first time in migration 0197. The
    # existing quota sat on SYNTHESIS, not on messages, so unlimited turns rode
    # behind nothing but the 30/hr burst cap — $2.16-3.46/hour sustained.
    lifetime_coach_turns: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    #: VESTIGIAL since 0197. Free allowances are lifetime, so no window rolls and
    #: nothing reads this. Kept because it is the only record of when a window
    #: last reset, which a revert would need; drop it once the model settles.
    monthly_quota_reset_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cv_uploads_lifetime: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Bucket A A21 (migration 0093). Calendar-month CV upload counter that
    # supersedes `cv_uploads_lifetime` for gating. The lifetime column stays in
    # place as a historical record; only this column drives quota checks.
    lifetime_cv_uploads: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Bucket A A18 (migration 0097). Lifetime counter for the
    # mock-interview wow-trigger: free tier 1/lifetime, Pro unlimited.
    # See docs/14-pricing.md.
    lifetime_mock_interviews: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    intent_answer: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    intent_path: Mapped[str] = mapped_column(
        String(16), nullable=False, default="", server_default=""
    )
    interface_language: Mapped[str] = mapped_column(
        String(5), nullable=False, default="en", server_default="en"
    )
    cv_language: Mapped[str] = mapped_column(
        String(5), nullable=False, default="en", server_default="en"
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    # Timestamp of the account's FIRST successful magic-link verify (migration
    # 0189). Set once in verify_magic_link, then immutable. Drives signup-vs-
    # login classification (frontend /onboarding-vs-/home routing, the
    # signup_completed/login_completed funnel event, and new-device-notice
    # suppression). NULL = never verified yet, so the next verify IS the signup.
    first_verified_at: Mapped[datetime | None] = mapped_column(nullable=True)
    last_home_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # When the weekly memory review last read this account's coach memory
    # (migration 0286, agents/memory_review.py).
    coach_memory_reviewed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # GDPR Art. 9(2)(a) explicit consent for mood-tracking (migration 0186,
    # docs/18-dpia-draft.md risk 2). NULL = not consented (or withdrawn) —
    # POST /accounts/me/mood is gated on this being set. Distinct from the
    # existing informational "why are we asking?" disclosure panel
    # (MoodCheckIn.tsx) — that panel explains the processing; this column is
    # the actual consent record. Granting/revoking both emit an AuthEvent row
    # so consent history survives a later withdrawal (the column itself only
    # holds current state).
    mood_tracking_consent_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # GDPR Art. 9(2)(a) explicit consent for the coach (migration 0200,
    # docs/18-dpia-draft.md risks 2b + 2c). Covers BOTH the distress
    # classifier in `agents/safety.py` and the stored transcript in
    # `coach_sessions.messages` — they are one Art. 9 problem, not two.
    # Earlier analysis exempted the classifier because nothing is retained;
    # that was true of its output and false of its input. NULL = not
    # consented (or withdrawn), and POST /coach/sessions and
    # POST /coach/sessions/{id}/message are both gated on it.
    #
    # Withdrawing removes the COACH, not the product — Career Base, CVs,
    # job-fit, achievements and psychometrics all keep working. That is what
    # the free-consent argument rests on (EDPB 05/2020 paras 46-49 forbid
    # *degrading* a service; removing one feature cleanly is a different
    # thing), so do not extend this gate to non-coach surfaces without
    # re-reading that reasoning. Granting/revoking both emit an AuthEvent so
    # the history survives withdrawal.
    coach_consent_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # Cross-tab learning switch (migration 0226). When on, features write
    # `profile_signals` rows that the nightly pass folds into memory and
    # suggestions. Signals are recorded only when this is on AND coach consent
    # is given, because they feed coach memory. Off deletes pending signals.
    profile_learning_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    # Which invite code (if any) this account redeemed at signup — attribution
    # for the friends-and-family gate (migration 0174). SET NULL so revoking or
    # deleting a code never blocks account deletion / GDPR erasure.
    invite_code_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("invite_codes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,  # ix_accounts_invite_code_id (migration 0175)
    )


class MagicToken(Base):
    __tablename__ = "magic_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="magic_tokens_token_hash_key"),
        Index("ix_magic_tokens_token_hash", "token_hash"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    # Migration 0208: sha256 of the login-binding cookie set on the browser
    # that requested this link (None on older tokens), and the invite code a
    # new user presented — redeemed at verify, not at request.
    browser_binding_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    invite_code_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("invite_codes.id", ondelete="SET NULL"),
        nullable=True,
    )


class EmailChangeToken(Base):
    """Token for changing an account's login email. Kept separate from
    MagicToken so a login token can never swap an identity. The verify link
    is sent to the NEW address (ownership proof); on confirm the account email
    is swapped and all sessions revoked. Migration 0119."""

    __tablename__ = "email_change_tokens"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    new_email: Mapped[str] = mapped_column(String(255), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)


def compose_full_name(first: str | None, last: str | None) -> str:
    """Derive the synced full `name` from the parts. The ONLY way `accounts.name`
    should be written — keeps the derived field from drifting from first/last."""
    return " ".join(p for p in ((first or "").strip(), (last or "").strip()) if p)


def split_full_name(full: str | None) -> tuple[str | None, str | None]:
    """Best-effort split of a full name into (first, last): first token is the
    given name, the remainder is the surname. One token → first only. Used to
    seed first/last from an imported CV's full name (seed-only, user-editable)."""
    tokens = (full or "").strip().split()
    if not tokens:
        return None, None
    if len(tokens) == 1:
        return tokens[0], None
    return tokens[0], " ".join(tokens[1:])


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
