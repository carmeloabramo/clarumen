"""Time-based retention sweep for auth audit data, product analytics and
closed coach transcripts.

Five policies. Four at 90 days, one at 12 months:

  - api_write_flags (added 2026-11-13): blank `raw_value` — the user's own
    flagged text — on rows older than 90 days, unless an admin escalated the
    flag. The row stays as the audit record.

  - auth_events: anonymise (account_id -> NULL) rows older than 90 days. The
    row itself (event_type, ip, ua, timeline) stays for aggregate forensics;
    only the link to a specific person is dropped.
  - auth_sessions: delete revoked sessions older than 90 days. They are already
    dead (every reader filters revoked_at IS NULL); keeping them forever just
    grows the table.
  - events (product analytics, P4): anonymise (account_id + distinct_id ->
    NULL) rows older than 90 days. Aggregate counts (funnel, surface usage)
    survive; the pseudonymous link doesn't outlive its purpose. This states
    the explicit retention position the DPIA draft flags as open, and keeps
    the Privacy page's "aggregated, pseudonymous" claim honest as P4's
    surface-view telemetry multiplies event volume.

  - coach_sessions (GDPR Art. 5(1)(e), added 2026-08-28): delete CLOSED
    sessions whose last activity is older than 12 months. Open sessions are
    never touched at any age — an open session is work in progress.

    Why this exists at all: until 2026-08-28 coach transcripts had no
    retention policy, and three passes of legal analysis missed it because
    each argued about the distress classifier (which stores nothing) rather
    than the transcript it reads (which stored everything, forever). See the
    2026-08-28 ADR in docs/13-decisions.md.

    Why deletion rather than anonymisation, unlike the three policies above:
    the transcript IS the personal data. There is no useful residue to keep
    once the link is dropped, and a de-identified coaching conversation is
    still a coaching conversation.

    Why 12 months is defensible: continuity — the stated purpose for keeping
    transcripts — is served by `coach_memory`, a rolling LLM-distilled digest
    compacted on session close and injected into the coach's system blocks.
    The raw transcript is not the continuity mechanism, so it is not
    "necessary" past the point the digest exists. 12 months also matches the
    stage-2 auth_events purge, so one number covers both.

    Memory distilled from these transcripts has its own, later rule since
    2026-12-05 (see "Coach memory entries" below): it does not expire with
    the transcript. Do not describe this sweep as "coach data expires after
    12 months"; it is the transcripts that expire.

Coach memory entries (`coach_memory_entries`, owner decision 2026-12-05):
    a NON-PINNED entry is deleted once every session it came from has been
    swept AND it has not been confirmed again (`observed_at`, migration 0225)
    for 12 months after those transcripts expired — in practice two years after
    the candidate last said it. Pinned entries are the user's own words and
    stay until the user forgets them or the account is erased. An entry still
    tied to a live session (an open one, or a closed one inside its 12 months)
    is kept. This closes docs/22-ropa.md open item 8.

Idempotent and safe to run on any schedule — the worker calls it daily. If the
worker is scaled to N replicas each runs it; the second pass simply matches
zero rows.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import String, cast, delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.models.api_write_flag import APIWriteFlag
from app.models.auth_event import AuthEvent
from app.models.auth_session import AuthSession
from app.models.coach_memory import CoachMemoryEntry
from app.models.coach_session import CoachSession
from app.models.event import Event
from app.models.mcp_token import MCPToken
from app.models.mcp_tool_call import MCPToolCall
from app.models.oauth import OAuthClient, OAuthCode, OAuthGrant, OAuthToken
from app.models.profile_preference import ProfilePreference
from app.models.profile_signal import ProfileSignal
from app.services.injection_filter import ERASED_MARKER, EXPIRED_MARKER

log = logging.getLogger(__name__)

AUTH_EVENT_RETENTION_DAYS = 90
REVOKED_SESSION_RETENTION_DAYS = 90
EVENTS_RETENTION_DAYS = 90
# GDPR Art. 5(1)(e). 12 months, not 90 days: a coach transcript is the working
# record of a real conversation, and continuity is carried by `coach_memory`
# rather than the raw text. Closed sessions only.
COACH_SESSION_RETENTION_DAYS = 365
# Coach memory outlives its transcripts by this long (owner decision
# 2026-12-05). Measured from the entry's `observed_at`, so the effective age at
# deletion is COACH_SESSION_RETENTION_DAYS + this.
COACH_MEMORY_RETENTION_DAYS_AFTER_SOURCES = 365
# Cross-tab learning signals (0226) are working input for the nightly pass,
# not a record: what they teach lives on in memory. 90 days covers a pass that
# was paused or failing for a while, then the raw rows go, consumed or not.
PROFILE_SIGNAL_RETENTION_DAYS = 90
# Preference suggestions the user never answered, and ones they dismissed
# (kept only so the nightly pass doesn't repeat itself), go after 90 days.
# Confirmed preferences are the user's own and stay for the life of the account.
PREFERENCE_SUGGESTION_RETENTION_DAYS = 90
# Injection-filter flags keep up to 4,000 characters of the user's own text
# (`api_write_flags.raw_value`) so an admin can triage them. 90 days is ample
# for triage; after that the text goes and the row stays as the audit record.
# Flags an admin marked `escalated` are an open investigation and are kept
# until that status changes.
API_WRITE_FLAG_TEXT_RETENTION_DAYS = 90


def _sweep_oauth(db: Session, *, now: datetime, revoked_cutoff: datetime) -> int:
    """OAuth (0293): codes a day after they expire; tokens a day after they
    expire or were revoked; revoked grants after 90 days (their tokens
    cascade); registered clients nobody connected within 30 days."""
    day_ago = now - timedelta(days=1)
    n = db.execute(delete(OAuthCode).where(OAuthCode.expires_at < day_ago)).rowcount or 0
    n += (
        db.execute(
            delete(OAuthToken).where(
                or_(OAuthToken.expires_at < day_ago, OAuthToken.revoked_at < day_ago)
            )
        ).rowcount
        or 0
    )
    n += (
        db.execute(
            delete(OAuthGrant).where(
                OAuthGrant.revoked_at.is_not(None), OAuthGrant.revoked_at < revoked_cutoff
            )
        ).rowcount
        or 0
    )
    n += (
        db.execute(
            delete(OAuthClient).where(
                OAuthClient.created_at < now - timedelta(days=30),
                ~select(OAuthGrant.id).where(OAuthGrant.client_pk == OAuthClient.id).exists(),
                ~select(OAuthCode.id).where(OAuthCode.client_pk == OAuthClient.id).exists(),
            )
        ).rowcount
        or 0
    )
    return n


def sweep(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Run every retention policy. Returns counts for observability."""
    now = now or datetime.now(UTC)
    event_cutoff = now - timedelta(days=AUTH_EVENT_RETENTION_DAYS)
    session_cutoff = now - timedelta(days=REVOKED_SESSION_RETENTION_DAYS)

    anonymised = (
        db.execute(
            update(AuthEvent)
            .where(
                AuthEvent.account_id.is_not(None),
                AuthEvent.created_at < event_cutoff,
            )
            .values(account_id=None)
        ).rowcount
        or 0
    )

    deleted_sessions = (
        db.execute(
            delete(AuthSession).where(
                AuthSession.revoked_at.is_not(None),
                AuthSession.revoked_at < session_cutoff,
            )
        ).rowcount
        or 0
    )

    # Revoked MCP personal access tokens (0289): same 90-day window as
    # revoked sessions; the create/revoke events stay in auth_events.
    deleted_mcp_tokens = (
        db.execute(
            delete(MCPToken).where(
                MCPToken.revoked_at.is_not(None),
                MCPToken.revoked_at < session_cutoff,
            )
        ).rowcount
        or 0
    )

    # MCP tool-call audit rows (0290): tool name and outcome only, kept as
    # long as auth events.
    mcp_calls_deleted = (
        db.execute(
            delete(MCPToolCall).where(
                MCPToolCall.created_at < now - timedelta(days=EVENTS_RETENTION_DAYS)
            )
        ).rowcount
        or 0
    )

    oauth_deleted = _sweep_oauth(db, now=now, revoked_cutoff=session_cutoff)

    analytics_cutoff = now - timedelta(days=EVENTS_RETENTION_DAYS)
    analytics_anonymised = (
        db.execute(
            update(Event)
            .where(
                Event.account_id.is_not(None),
                Event.created_at < analytics_cutoff,
            )
            .values(account_id=None, distinct_id=None)
        ).rowcount
        or 0
    )

    # GDPR Art. 5(1)(e) — closed coach transcripts. `status != "open"` rather
    # than `== "closed"` so any future terminal status is swept by default:
    # forgetting to add a status here would silently retain forever, which is
    # the failure this policy exists to end. `updated_at` rather than
    # `created_at` — a long-running session should age from its last activity,
    # not from when it was opened.
    #
    # Relies on DB-level ondelete for the three tables that reference
    # coach_sessions.id — coach_extraction_proposals (CASCADE),
    # coach_commitments (CASCADE), agent_refusals (SET NULL). A bulk delete
    # bypasses ORM-level cascades, so if a future FK is added WITHOUT an
    # ondelete clause this sweep starts raising IntegrityError rather than
    # silently orphaning. That is the correct failure direction.
    coach_cutoff = now - timedelta(days=COACH_SESSION_RETENTION_DAYS)
    coach_sessions_deleted = (
        db.execute(
            delete(CoachSession).where(
                CoachSession.status != "open",
                CoachSession.updated_at < coach_cutoff,
            )
        ).rowcount
        or 0
    )

    # GDPR Art. 5(1)(e) — coach memory. Runs AFTER the transcript delete so a
    # session swept in this same pass already counts as gone. Non-pinned only;
    # "every source gone" is a NOT EXISTS over the entry's JSONB id list, so an
    # entry with no sources at all (the 0193 legacy backfill) qualifies on age.
    memory_cutoff = (
        now
        - timedelta(days=COACH_SESSION_RETENTION_DAYS + COACH_MEMORY_RETENTION_DAYS_AFTER_SOURCES)
    ).date()
    live_source = (
        select(CoachSession.id)
        .where(CoachMemoryEntry.source_session_ids.has_key(cast(CoachSession.id, String)))
        .exists()
    )
    memory_entries_deleted = (
        db.execute(
            delete(CoachMemoryEntry).where(
                CoachMemoryEntry.pinned.is_(False),
                CoachMemoryEntry.observed_at < memory_cutoff,
                ~live_source,
            )
        ).rowcount
        or 0
    )

    # GDPR Art. 5(1)(e) — cross-tab learning signals (0226).
    signal_cutoff = now - timedelta(days=PROFILE_SIGNAL_RETENTION_DAYS)
    profile_signals_deleted = (
        db.execute(delete(ProfileSignal).where(ProfileSignal.created_at < signal_cutoff)).rowcount
        or 0
    )

    # GDPR Art. 5(1)(e) — unanswered and dismissed preference suggestions (0227).
    pref_cutoff = now - timedelta(days=PREFERENCE_SUGGESTION_RETENTION_DAYS)
    preference_suggestions_deleted = (
        db.execute(
            delete(ProfilePreference).where(
                ProfilePreference.status.in_(("suggested", "dismissed")),
                func.coalesce(ProfilePreference.resolved_at, ProfilePreference.created_at)
                < pref_cutoff,
            )
        ).rowcount
        or 0
    )

    # GDPR Art. 5(1)(e) — flagged free text. Until 2026-11 this table had no
    # retention position at all (pre-launch audit #8).
    flag_cutoff = now - timedelta(days=API_WRITE_FLAG_TEXT_RETENTION_DAYS)
    flag_texts_expired = (
        db.execute(
            update(APIWriteFlag)
            .where(
                APIWriteFlag.created_at < flag_cutoff,
                APIWriteFlag.raw_value.not_in([ERASED_MARKER, EXPIRED_MARKER]),
                or_(APIWriteFlag.status.is_(None), APIWriteFlag.status != "escalated"),
            )
            .values(raw_value=EXPIRED_MARKER)
        ).rowcount
        or 0
    )

    db.commit()
    counts = {
        "auth_events_anonymised": anonymised,
        "revoked_sessions_deleted": deleted_sessions,
        "revoked_mcp_tokens_deleted": deleted_mcp_tokens,
        "mcp_tool_calls_deleted": mcp_calls_deleted,
        "oauth_rows_deleted": oauth_deleted,
        "analytics_events_anonymised": analytics_anonymised,
        "coach_sessions_deleted": coach_sessions_deleted,
        "coach_memory_entries_deleted": memory_entries_deleted,
        "profile_signals_deleted": profile_signals_deleted,
        "preference_suggestions_deleted": preference_suggestions_deleted,
        "flag_texts_expired": flag_texts_expired,
    }
    if any(counts.values()):
        log.info("retention sweep: %s", counts)
    return counts
