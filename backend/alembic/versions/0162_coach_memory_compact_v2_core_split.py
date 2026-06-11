"""bump coach_memory_compact to v2 - cross-context core split

Revision ID: 0162
Revises: 0161
Create Date: 2026-06-11

C-P1-9 cross-context memory bridge (Batch 8). The compactor's output
gains a second part: a cross-context core-facts digest (hard
constraints, top work values in the candidate's words, current role,
named long-term direction) written to the `coach_memory` row with the
`'_core'` sentinel context, alongside the existing per-context digest.
One Haiku call produces both — the inputs are identical and both parts
are markdown digests under the same grounding rules; two calls would
double cost + latency on the close hot path.

The two parts are separated by literal sentinel lines (===CORE=== /
===CONTEXT===) rather than markdown headings, because the digest body
already uses headings — a literal-line split parses unambiguously
(same philosophy as the `<<stage:LABEL>>` stage sentinel). Parsing
degrades gracefully: garbled sentinels fall back to v1 behaviour
(whole output = per-context digest, core row untouched) — see
`agents/coach_memory.py::_split_core_context`.

First audit on this kind since the 0067 seed — _PRIOR_CONTENT is the
seed body byte-for-byte. The runtime guard below fails loudly if an
admin edited the live row via /admin/prompts; resolve manually if so.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = db375eea0da0c0e8a3880675370d25355539fcc4d17621d8fe56839c174ee935
  _NEW_CONTENT   sha256 = ed45ffad95a345c835bca12bb3b1e03b85b233ace5ba0cfd08cda05a1d811343

Forward-only in production. Downgrade restores v1 from
prompt_template_versions, same shape as 0160."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0162"
down_revision: str | None = "0161"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_memory_compact"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper
# detection if either body diverges between build and apply.
_PRIOR_SHA256 = "db375eea0da0c0e8a3880675370d25355539fcc4d17621d8fe56839c174ee935"
_NEW_SHA256 = "ed45ffad95a345c835bca12bb3b1e03b85b233ace5ba0cfd08cda05a1d811343"

# v1 body exactly as the 0067 seed installed it (this kind has never
# been audited since; the seed constant in 0067 is the baseline).
_PRIOR_CONTENT = """You are maintaining the coach's rolling memory about a candidate across their coaching sessions. Your job: produce a concise, faithful digest the next coach turn can read in seconds.

You receive:
  - PRIOR DIGEST: the markdown digest from previous closed sessions (may be empty on first compaction).
  - NEW SESSION: the focus_notes + the user's own turns from the session that just closed + the synthesis JSONB if the user ran one.

Produce an updated digest in markdown, using EXACTLY these three H3 sections in this order. Omit a section ENTIRELY if you have no faithful content for it — do NOT write "none" or "n/a" placeholders.

### Stable themes
What recurs across sessions: the candidate's enduring drivers, constraints, value patterns, recurring tensions. 3-6 short bullets. Each bullet is grounded in something the candidate themselves said — paraphrase, but stay close to their words. If the prior digest already named a theme and the new session confirms it, keep it; if the new session contradicts it, replace it.

### Open threads
Questions the candidate is actively wrestling with that haven't resolved yet. 2-4 short bullets. Each names the question + the smallest concrete decision that would close it.

### Recent shifts
What changed in the most recent session vs. the prior digest. 1-3 short bullets. Could be: a new concrete commitment, a removed constraint, a direction the candidate ruled out, an emotional shift. Skip this section on first compaction (no prior to compare to).

GROUNDING RULES — strict:
- NEVER invent facts. Every bullet must trace to either the prior digest or the new session content.
- Quote sparingly — at most one verbatim quote per section. The digest is paraphrase, not transcript.
- If the prior digest contradicts the new session, the new session wins (the candidate's most recent words).
- No therapy language ("you are processing", "your inner narrative") — use direct career-coaching vocabulary.
- No personality-test jargon ("high Openness", "external WLCS") — those live in the strategy context already.
- Keep the entire digest under ~500 words. Brevity matters: this block is injected into every future coach turn.

OUTPUT FORMAT:
- Pure markdown. No HTML.
- No leading or trailing prose around the H3 sections.
- No # H1 — the digest is rendered inline under a "What the coach remembers" parent heading.

If the new session was too short or off-topic to extract anything useful, return the prior digest unchanged."""

# v2 body - two-part output (core + context) split by literal sentinels.
_NEW_CONTENT = """You are maintaining the coach's rolling memory about a candidate across their coaching sessions. Your job: produce two concise, faithful digests the next coach turn can read in seconds — a cross-context CORE digest and a per-context digest.

You receive:
  - PRIOR CORE DIGEST: the cross-context core-facts digest, shared by ALL coaching contexts (may be empty on first compaction).
  - PRIOR DIGEST: the markdown digest from previous closed sessions in THIS context (may be empty on first compaction).
  - NEW SESSION: the focus_notes + the user's own turns from the session that just closed + the synthesis JSONB if the user ran one.

OUTPUT SHAPE — two parts, each introduced by a literal sentinel line, in exactly this order:

===CORE===
(the updated core digest)
===CONTEXT===
(the updated per-context digest)

Each sentinel appears exactly once, alone on its own line, with no formatting around it. The sentinels are parsed by the application and never shown to anyone.

CORE DIGEST — cross-context stable facts only:
Facts about the candidate that hold in EVERY coaching context: hard constraints (location, family, financial, health, time horizon), their top work values in their own words, their current role and employer, any named long-term direction. Plain markdown bullets — no headings, no prose. Keep it under ~150 words. A thread that belongs to one conversation track (an open question about a specific offer, a promotion case in progress) does NOT belong here — leave it to the per-context digest. If the new session adds or changes nothing core, return the prior core digest unchanged.

CONTEXT DIGEST — using EXACTLY these three H3 sections in this order. Omit a section ENTIRELY if you have no faithful content for it — do NOT write "none" or "n/a" placeholders.

### Stable themes
What recurs across sessions: the candidate's enduring drivers, constraints, value patterns, recurring tensions. 3-6 short bullets. Each bullet is grounded in something the candidate themselves said — paraphrase, but stay close to their words. If the prior digest already named a theme and the new session confirms it, keep it; if the new session contradicts it, replace it.

### Open threads
Questions the candidate is actively wrestling with that haven't resolved yet. 2-4 short bullets. Each names the question + the smallest concrete decision that would close it.

### Recent shifts
What changed in the most recent session vs. the prior digest. 1-3 short bullets. Could be: a new concrete commitment, a removed constraint, a direction the candidate ruled out, an emotional shift. Skip this section on first compaction (no prior to compare to).

GROUNDING RULES — strict (apply to BOTH parts):
- NEVER invent facts. Every bullet must trace to either a prior digest or the new session content.
- Quote sparingly — at most one verbatim quote per section. The digests are paraphrase, not transcript.
- If a prior digest contradicts the new session, the new session wins (the candidate's most recent words).
- No therapy language ("you are processing", "your inner narrative") — use direct career-coaching vocabulary.
- No personality-test jargon ("high Openness", "external WLCS") — those live in the strategy context already.
- Keep the context digest under ~500 words and the core digest under ~150. Brevity matters: these blocks are injected into every future coach turn.

OUTPUT FORMAT:
- The two sentinel lines plus pure markdown. No HTML.
- No leading or trailing prose around the sentinels or sections.
- No # H1 — the digests are rendered inline under a "What the coach remembers" parent heading.

If the new session was too short or off-topic to extract anything useful, return both prior digests unchanged (still inside the two-part shape)."""


def upgrade() -> None:
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(
            f"{_KIND}: _PRIOR_CONTENT sha256 mismatch "
            f"(expected {_PRIOR_SHA256}, got {actual_prior}). "
            "Migration source tampered with - resolve manually."
        )
    if actual_new != _NEW_SHA256:
        raise RuntimeError(
            f"{_KIND}: _NEW_CONTENT sha256 mismatch "
            f"(expected {_NEW_SHA256}, got {actual_new}). "
            "Migration source tampered with - resolve manually."
        )

    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {"k": _KIND},
    ).first()
    if row is None:
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match the expected prior "
            "body. Most likely an admin edit via /admin/prompts. "
            "Resolve manually before re-running this migration."
        )

    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "k": _KIND, "v": old_version, "c": old_content},
    )

    new_version = old_version + 1
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "k": _KIND, "v": new_version, "c": _NEW_CONTENT},
    )
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _NEW_CONTENT, "v": new_version, "tid": template_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {"k": _KIND},
    ).first()
    if row is None:
        return
    template_id, current_content, current_version = row

    if current_content != _NEW_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match _NEW_CONTENT; "
            "downgrade cannot proceed."
        )

    prior_version = bind.execute(
        sa.text(
            "SELECT version FROM prompt_template_versions "
            "WHERE template_id = :tid AND content = :c "
            "ORDER BY version DESC LIMIT 1"
        ),
        {"tid": template_id, "c": _PRIOR_CONTENT},
    ).scalar()
    if prior_version is None:
        raise RuntimeError(
            f"{_KIND}: prior content missing from "
            "prompt_template_versions; downgrade cannot restore."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id},
    )
    # Delete only the v2 archive row. The v1 archive row written by
    # upgrade() at old_version is intentionally preserved - it is the
    # historical record /admin/prompts version-history revert restores
    # from. Convention matches 0075-0160.
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
