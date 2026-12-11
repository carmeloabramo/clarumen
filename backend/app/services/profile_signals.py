"""Profile signals: the cross-tab ledger that feeds the user profile.

Every feature that learns something about the user outside the coach writes a
small deterministic row here, with no LLM call. The nightly consolidation pass
reads the unconsumed rows and turns them into memory edits and suggestions the
user confirms.

Contract for callers
--------------------
- Call `record()` (or `record_edit()`) inside the request's transaction,
  before its commit. Nothing here commits.
- Recording can never fail the caller: each write runs in a SAVEPOINT and any
  error is logged and swallowed. A lost signal costs a little learning; a 500
  on "move job to Closed" costs the user.
- Nothing is recorded unless the account has the learning switch on AND has
  given coach consent, since signals exist only to feed coach memory.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.profile_signal import ProfileSignal

log = logging.getLogger(__name__)

KINDS: frozenset[str] = frozenset(
    {
        "job_outcome",  # a job reached Closed / Offer with a reason
        "assessment_gaps",  # a job-fit assessment named blocker / soft gaps
        "mock_interview_completed",  # a mock interview finished, with its gap lines
        "tailored_cv_edited",  # the user edited a tailored CV
        "cover_letter_edited",  # the user edited a cover letter
        "proposal_dismissed",  # the user rejected a coach suggestion
        # Capture layer (services/capture.py, MCP plan Phase 1a): the durable
        # row lives in user_notes / external_test_results; this is the
        # learning copy.
        "note_saved",  # the user saved a note about their career
        "job_note_saved",  # the user saved a note on one job
        "test_result_added",  # a result from a test taken outside Clarumen
    }
)

# Edit signals keep the first and latest text of the document so the nightly
# pass can diff them. Capped so a pasted novel can't bloat the row.
MAX_EDIT_CHARS = 12_000
MAX_TEXT_CHARS = 600


def clip(text: str | None, limit: int = MAX_TEXT_CHARS) -> str:
    s = (text or "").strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def learning_enabled(db: Session, account_id: UUID) -> bool:
    row = db.execute(
        select(Account.profile_learning_enabled, Account.coach_consent_at).where(
            Account.id == account_id
        )
    ).one_or_none()
    if row is None:
        return False
    enabled, consent_at = row
    return bool(enabled) and consent_at is not None


def record(
    db: Session,
    account_id: UUID,
    *,
    source: str,
    kind: str,
    payload: dict[str, Any],
    source_id: UUID | None = None,
    replace_pending: bool = False,
) -> None:
    """Stage one signal. `replace_pending` overwrites an unconsumed signal of
    the same kind for the same source row instead of adding a second one
    (a job whose outcome is edited twice before the nightly pass)."""
    if kind not in KINDS:
        raise ValueError(f"unknown profile signal kind {kind!r}")
    try:
        with db.begin_nested():
            if not learning_enabled(db, account_id):
                return
            existing = _pending(db, account_id, kind, source_id) if replace_pending else None
            if existing is not None:
                existing.payload = payload
            else:
                db.add(
                    ProfileSignal(
                        account_id=account_id,
                        source=source,
                        source_id=source_id,
                        kind=kind,
                        payload=payload,
                    )
                )
    except Exception:
        log.exception("profile signal %s not recorded for account %s", kind, account_id)


def record_edit(
    db: Session,
    account_id: UUID,
    *,
    kind: str,
    source_id: UUID,
    before: str | None,
    after: str | None,
    context: dict[str, Any] | None = None,
) -> None:
    """Coalesce edits to one document into one pending signal.

    Editors autosave, so a single editing session is dozens of PUTs. The first
    save records the text as it was before ANY edit (`before`); later saves
    only move `after`. The nightly pass sees one before/after pair per
    document per day, not a stream of keystrokes.
    """
    if kind not in ("tailored_cv_edited", "cover_letter_edited"):
        raise ValueError(f"{kind!r} is not an edit signal")
    before_s = (before or "")[:MAX_EDIT_CHARS]
    after_s = (after or "")[:MAX_EDIT_CHARS]
    if before_s == after_s:
        return
    try:
        with db.begin_nested():
            if not learning_enabled(db, account_id):
                return
            existing = _pending(db, account_id, kind, source_id)
            if existing is not None and not existing.payload.get("sealed"):
                # Reassign, don't mutate: JSONB columns don't track in-place
                # dict changes.
                existing.payload = {**existing.payload, "after": after_s}
                return
            db.add(
                ProfileSignal(
                    account_id=account_id,
                    source="jobs",
                    source_id=source_id,
                    kind=kind,
                    payload={**(context or {}), "before": before_s, "after": after_s},
                )
            )
    except Exception:
        log.exception("profile signal %s not recorded for account %s", kind, account_id)


def seal_pending_edit(db: Session, account_id: UUID, *, kind: str, source_id: UUID) -> None:
    """The document is about to be regenerated by the AI. Close the pending
    edit signal so it keeps the user's edits up to now, and the next save
    starts a fresh before/after pair against the regenerated text (otherwise
    the regeneration itself would read as a user edit)."""
    try:
        with db.begin_nested():
            existing = _pending(db, account_id, kind, source_id)
            if existing is not None and not existing.payload.get("sealed"):
                existing.payload = {**existing.payload, "sealed": True}
    except Exception:
        log.exception("profile signal %s not sealed for account %s", kind, account_id)


def discard_pending(db: Session, account_id: UUID) -> int:
    """Delete the account's unconsumed signals (learning switched off).
    Consumed rows are already folded in and go with the retention sweep."""
    return (
        db.execute(
            delete(ProfileSignal).where(
                ProfileSignal.account_id == account_id,
                ProfileSignal.consumed_at.is_(None),
            )
        ).rowcount
        or 0
    )


def _pending(
    db: Session, account_id: UUID, kind: str, source_id: UUID | None
) -> ProfileSignal | None:
    q = select(ProfileSignal).where(
        ProfileSignal.account_id == account_id,
        ProfileSignal.kind == kind,
        ProfileSignal.consumed_at.is_(None),
    )
    q = q.where(
        ProfileSignal.source_id.is_(None)
        if source_id is None
        else ProfileSignal.source_id == source_id
    )
    return db.execute(q.order_by(ProfileSignal.created_at.desc()).limit(1)).scalar_one_or_none()
