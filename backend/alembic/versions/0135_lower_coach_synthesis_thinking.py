"""lower thinking_effort to 'medium' on coach synthesis kinds (504 mitigation)

Revision ID: 0135
Revises: 0134
Create Date: 2026-06-01

Production 504 on coach synthesis. User account 1b1f0abb-...-0bd0f, session
f09b7d4c-...-dec0e, context='coach', 2026-06-01 04:02 UTC. The session's
`synthesis` JSONB never persisted — the `db.commit()` at `api/coach.py:498`
never ran, so the Anthropic call was cancelled mid-flight when the proxy
hung up.

The 0057 ADR predicted the symptom exactly: '60s pinpoints the reverse
proxy `proxy_read_timeout` default as the cutter'. Live diagnostic on the
NAS confirmed `ix-nginx-proxy-manager-npm-1` (jc21/nginx-proxy-manager:2.14.0)
sits in front of the clarumen-web nginx and inherits nginx's default
60s `proxy_read_timeout`. The frontend container's nginx has 120s, but
NPM is upstream and wins.

Migration 0058 deliberately kept coach synthesis kinds at thinking_effort=
'high' against the 504 mitigation sweep that dropped every other
synchronous agent to 'low' or 'medium'. The 0058 docstring justified
it with 'a session UI where the user expects a longer wait and the depth
payoff is largest'. That trade-off was correct until someone actually
hit the limit. Today they did. We reverse the 0058 trade-off for the
four synthesis kinds (the original three from 0058 plus the
salary-negotiation kind added later in migration 0104), moving them
from 'high' to 'medium' — not all the way to 'low' (the 0058 author's
depth concern is still real; medium is the conservative middle).

This migration is half of a two-part mitigation:
- This migration: thinking_effort 'high' → 'medium' on four synthesis kinds.
- agents/coach.py: max_tokens 12000 → 8000 in coach_synthesize().

Expected effect: ~40-70s p95 end-to-end on Opus 4.7 with a 20-message
transcript (vs ~90-180s previously). Comfortably under NPM's 60s when
Anthropic responds normally; under nginx's 120s even on a bad day.

A separate operational change — raising NPM's per-host
`proxy_read_timeout` to 180s on the clarumen virtual host via the NPM UI's
Advanced tab — is not in this migration's scope but is the recommended
companion. It buys headroom even if a future synthesis prompt grows
heavier; it lives in the deploy doc, not the codebase.

Phase 3 — converting POST /coach/sessions/{id}/synthesize from a sync JSON
endpoint to an SSE endpoint that streams Anthropic deltas — is the proper
fix and is tracked separately. It would defeat any read-timeout regardless
of total duration. Deferred because partial-JSON streaming requires real
design work (raw-text-streamed-then-parsed vs structured tool_use deltas);
Phase 2 buys the time.

Forward-only in production per docs/12-cloud-migration-checklist.md.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0135"
down_revision: str | None = "0134"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_KINDS = (
    "coach_synthesis",
    "coach_offer_decision_synthesis",
    "coach_promotion_synthesis",
    "coach_negotiation_synthesis",
)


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
            ).bindparams(k=kind, e="high")
        )
