"""lower interview_prep thinking_effort from medium to low (504 mitigation)

Revision ID: 0057
Revises: 0056
Create Date: 2026-05-17

User reported HTTP 504 ~60s after clicking "Generate" under interview
prep. 60s pinpoints the reverse proxy `proxy_read_timeout` default as
the cutter — not Cloudflare (~100s) and not the backend's own httpx
client (120s, which would surface as 502 instead).

Two mitigations land in the same ship:
- This migration drops `interview_prep.thinking_effort` from 'medium'
  to 'low'. Medium effort + max_tokens=10000 on Opus 4.7 routinely
  takes 90-150s end-to-end; low effort + max_tokens=6000 (the matching
  code change in agents/interview.py) brings p95 well under 60s.
- `agents/interview.py` lowers `max_tokens` from 10000 to 6000.

Latency is a hard correctness boundary for synchronous endpoints
behind a reverse proxy. Until the surface moves to streaming or a
background-job pattern, the thinking budget must be sized to fit
within the proxy timeout window.

The other 'medium'-effort agents (cv_composer, cover_letter,
assessment) carry the same latent risk but haven't surfaced 504s in
production telemetry yet. Triage if and when they do.

Forward-only in production per docs/12-cloud-migration-checklist.md.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0057"
down_revision: str | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE prompt_templates SET thinking_effort = :e WHERE kind = :k"
        ).bindparams(k="interview_prep", e="low")
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE prompt_templates SET thinking_effort = :e WHERE kind = :k"
        ).bindparams(k="interview_prep", e="medium")
    )
