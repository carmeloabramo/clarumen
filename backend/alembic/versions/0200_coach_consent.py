"""add accounts.coach_consent_at - GDPR Art. 9(2)(a) explicit consent for the coach

Revision ID: 0200
Revises: 0199
Create Date: 2026-08-28

Closes DPIA risk 2b/2c (docs/18-dpia-draft.md), the item the legal register
tracked as LR1. Two things sit behind this column, and they were treated as
one problem only after 2026-08-28:

  1. `agents/safety.py` runs a distress classifier on every coach message.
  2. `coach_sessions.messages` stores the full transcript that classifier
     reads, for the life of the account.

Every earlier version of the analysis argued (1) was acceptable because
nothing is retained. True of the classifier's output, false of its input —
which is where any actual health disclosure lives. Both are Art. 9
processing: OT (C-184/20) makes inference "by comparison or deduction"
special-category processing, and Lindenapotheke (C-21/23) sets the health
threshold at data permitting "conclusions to be drawn as to the health
status" at a "certain degree of probability".

Art. 6 was already settled by EDPB Guidelines 05/2020 paras 31-32
(Art. 6(1)(b) contract). Art. 9 needed a condition, and walking Art. 9(2)
leaves only (a) explicit consent: (c) vital interests is closed by its
"physically or legally incapable of giving consent" requirement, and
(g)/(h)/(i) all need a Union or Member State law we do not have.

New nullable column accounts.coach_consent_at:
  - NULL       - not consented (default), or previously withdrawn
  - timestamp  - consent granted at this time

Deliberately mirrors accounts.mood_tracking_consent_at (migration 0186) —
same shape, same auth_events history, same one-click withdrawal — because
that pattern already survived one review and the two consents are the same
legal instrument applied to different features.

The design point that makes the consent free: refusing it makes the COACH
unavailable, not the product. Career Base, master CVs, job-fit assessment,
achievements, documents and psychometrics all keep working. EDPB paras
46-49 forbid *degrading* a service on withdrawal (Example 9: an app working
"only to a limited extent"); removing one feature cleanly is a different
thing. That distinction is the one open point for counsel, and it is the
reason this is a separate column rather than a term in the contract.

Written by POST /accounts/me/coach-consent, cleared by DELETE (same
endpoint) - both emit an auth_events row (event_type
coach_consent_granted/coach_consent_revoked) so the consent history
survives withdrawal; the column itself only holds current state.
POST /coach/sessions and POST /coach/sessions/{id}/message are gated on it.

No backfill: existing accounts read as NULL (not consented) - the correct
conservative default, and the same choice 0186 made. Accounts with existing
coach sessions keep that history and can still read it; they must grant
consent before sending another message. Retention of the existing
transcripts is a separate question, handled by services/retention.py.

Forward-only in production; downgrade drops the column for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0200"
down_revision: str | None = "0199"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("coach_consent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("accounts", "coach_consent_at")
