"""Capture + read admin moderation verdicts as guardrail training data.

An admin triaging /admin/moderation marks each flagged case `safe` (the
guardrail false-positived) or `unsafe` (confirmed). `create_label` resolves
the originating flag row into a self-contained, denormalised label snapshot
(see `app/models/moderation_label.py`); `list_labels` reads the corpus back
for the manual tuning loop documented in docs/05-agents.md.

The guardrails are prompt-classifiers (topic/distress) + regex
(injection/output), not fine-tuned weights — so labels feed curated eval
cases + prompt/regex edits, never an automatic update. See the 2026-06-16
ADR in docs/13-decisions.md.
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.api_write_flag import APIWriteFlag
from app.models.auth_event import AuthEvent
from app.models.moderation_label import ModerationLabel
from app.models.refusal import AgentRefusal

# source_type -> the guardrail the label trains. Keep in lockstep with the
# CHECK lists in migration 0171 / the ModerationLabel model.
_GUARDRAIL_BY_SOURCE: dict[str, str] = {
    "off_topic_refusal": "topic_classifier",
    "api_write_flag": "injection_filter",
    "output_flag": "output_filter",
    "spend_anomaly": "spend_anomaly",
}
SOURCE_TYPES = frozenset(_GUARDRAIL_BY_SOURCE)
VERDICTS = frozenset({"safe", "unsafe"})

# api_write_flag labels also drive the legacy triage status so the existing
# Unreviewed/Reviewed/... filter stays meaningful under one verdict UX.
_STATUS_BY_VERDICT = {"safe": "dismissed", "unsafe": "escalated"}


class SourceNotFound(Exception):
    """The referenced flag row does not exist (maps to 404 at the API)."""


def _resolve_source(
    db: Session, source_type: str, source_id: UUID
) -> tuple[str, str | None, UUID | None]:
    """Return (excerpt, prior_turn, account_id) snapshotted from the source.

    Raises SourceNotFound if the row is missing. Excerpts are already
    HTML-escaped at their source write paths (refusal / api-write); AuthEvent
    meta is machine-written, not user-rendered HTML.
    """
    if source_type == "off_topic_refusal":
        row = db.get(AgentRefusal, source_id)
        # Only off-topic refusals are a topic-classifier decision. Budget /
        # session-cap refusals are hard limits, not labellable false positives.
        if row is None or row.reason != "off_topic":
            raise SourceNotFound
        return row.raw_input, row.prior_assistant_turn, row.account_id

    if source_type == "api_write_flag":
        row = db.get(APIWriteFlag, source_id)
        if row is None:
            raise SourceNotFound
        return row.raw_value, None, row.account_id

    # output_flag / spend_anomaly both live in auth_events.
    ev = db.get(AuthEvent, source_id)
    if ev is None:
        raise SourceNotFound
    meta = ev.meta or {}
    if source_type == "output_flag":
        return str(meta.get("excerpt", "")), None, ev.account_id
    # spend_anomaly: synthesise a one-line summary — there is no user text to
    # train on; the label tunes thresholds, not few-shot.
    excerpt = (
        f"{meta.get('trip_reason', 'anomaly')}: "
        f"1h ${(meta.get('s_1h_cents', 0)) / 100:.2f}, "
        f"24h ${(meta.get('s_24h_cents', 0)) / 100:.2f}, "
        f"cap ${(meta.get('daily_cap_cents', 0)) / 100:.2f}"
    )
    return excerpt, None, ev.account_id


def create_label(
    db: Session,
    *,
    source_type: str,
    source_id: UUID,
    verdict: str,
    reviewed_by: UUID,
    note: str | None = None,
) -> ModerationLabel:
    """Upsert the admin's verdict for one flagged case. Re-labelling the same
    source overwrites the prior verdict (unique on source_type, source_id)."""
    if source_type not in SOURCE_TYPES:
        raise ValueError(f"unknown source_type: {source_type}")
    if verdict not in VERDICTS:
        raise ValueError(f"unknown verdict: {verdict}")

    excerpt, prior_turn, account_id = _resolve_source(db, source_type, source_id)
    guardrail = _GUARDRAIL_BY_SOURCE[source_type]

    label = db.execute(
        select(ModerationLabel).where(
            ModerationLabel.source_type == source_type,
            ModerationLabel.source_id == source_id,
        )
    ).scalar_one_or_none()
    if label is None:
        label = ModerationLabel(source_type=source_type, source_id=source_id)
        db.add(label)
    label.guardrail = guardrail
    label.verdict = verdict
    label.excerpt = excerpt
    label.prior_turn = prior_turn
    label.account_id = account_id
    label.note = note
    label.reviewed_by = reviewed_by

    # Keep the legacy api-write triage status in sync with the verdict.
    if source_type == "api_write_flag":
        flag = db.get(APIWriteFlag, source_id)
        if flag is not None:
            flag.status = _STATUS_BY_VERDICT[verdict]
            flag.reviewed_at = datetime.now(UTC)
            flag.reviewed_by = reviewed_by

    db.commit()
    db.refresh(label)
    return label


def list_labels(
    db: Session,
    *,
    guardrail: str | None = None,
    verdict: str | None = None,
    limit: int = 500,
) -> list[ModerationLabel]:
    """Read the labelled corpus, newest first — the tuning loop's read side."""
    stmt = select(ModerationLabel).order_by(ModerationLabel.created_at.desc()).limit(limit)
    if guardrail:
        stmt = stmt.where(ModerationLabel.guardrail == guardrail)
    if verdict:
        stmt = stmt.where(ModerationLabel.verdict == verdict)
    return list(db.execute(stmt).scalars().all())
