"""revert thinking_effort from low to medium on user-facing sync gens

Revision ID: 0059
Revises: 0058
Create Date: 2026-05-17

Migrations 0057 + 0058 lowered thinking_effort from medium → low on four
user-facing synchronous generation surfaces (interview_prep, assessment,
cv_composer, cover_letter) to mitigate a 60s reverse-proxy timeout. The
founder ran a quality A/B (commit f3d10a2) with 20 paired outputs
across 3 representative jobs and concluded that `low` cost real quality
on borderline cases — most strikingly on the TOPdesk Director of
Strategic Programs assessment, where `low` returned a "skip" verdict
that `medium` correctly framed as "apply with the M&A/corp-dev
framing". The same pattern recurred across cover_letter (medium
uniquely included the M&A framing argument), interview_prep (medium
added tactical coaching layer + the Blockpayd story for Uber), and
cv_composer (medium produced a Selected Career Highlights bullet
section absent from low).

The latency mitigation is shifted to a different layer: a paired
migration 0060 + backend background-task pattern auto-fires the
assessment when a job is saved, so the user no longer waits in front
of the spinner.

The max_tokens trims from 0057/0058 stay in place (interview 10k→6k,
assessor 16k→8k) — all medium outputs in the A/B fit under 5k output
tokens, so the trims give headroom without restoring the worst-case
latency.

Forward-only in production per docs/12-cloud-migration-checklist.md.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_KINDS = ("assessment", "cv_composer", "cover_letter", "interview_prep")


def upgrade() -> None:
    for kind in _KINDS:
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET thinking_effort = :e WHERE kind = :k"
            ).bindparams(k=kind, e="medium")
        )


def downgrade() -> None:
    for kind in _KINDS:
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET thinking_effort = :e WHERE kind = :k"
            ).bindparams(k=kind, e="low")
        )
