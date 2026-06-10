"""Generate migration 0160 (coach_system v6 -> v7) by byte-identity splice.

Same convention as `_gen_coach_system_v6.py`: the new body is DERIVED
from 0159's `_NEW_CONTENT` (parsed via AST, the same extraction
`tests/migrations/test_chain_drift.py` uses) with a fixed list of
exactly-once string replacements. Everything outside the named splices
is byte-identical to v6 by construction.

Three changes (docs/14-improvement-report.md C-P1-5, prompt-engineer
drafted, human-approved 2026-06-10 in-session):
  S1  Depth gate: three slots -> four (adds the values trade-off slot,
      grounded in the O*NET work-values data already in context) and a
      felt-sense readiness check at the synthesis-offer step (Gendlin
      focusing / somatic-marker signal — deliberately NOT a fifth slot,
      so the gate isn't over-tightened).
  S2  Depth-gate exemplar updated to the four-slot gate + the
      felt-sense failure mode ("Three-of-four is not the gate, and a
      full gate without checking how the summary lands is not the gate
      either.").
  S3  PRODUCTION CONTEXT assembly line: "5 blocks" -> "6 blocks" with
      the B25 tone directive as (5) — the drift 0159's own docstring
      deferred to this migration.

Invariants asserted after splicing: the four CORE PRINCIPLE blocks,
SESSION CONTRACTING, Personality data weaving, Commitment close,
Session closure, Memory usage, and the full STAGE SIGNAL ->
output-contract tail are byte-identical in both bodies. (The depth
gate + exemplar are deliberately the changed sections this time —
they are NOT in the invariant list, unlike v6.)

Run from backend/:  python scripts/_gen_coach_system_v7.py
"""
from __future__ import annotations

import ast
import hashlib
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
SOURCE_0159 = VERSIONS / "0159_coach_system_v6_battery_v2_icf.py"
TARGET = VERSIONS / "0160_coach_system_v7_depth_gate.py"


def _string_constant(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _extract_constant(path: Path, name: str) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == name
        ):
            value = _string_constant(node.value)
            if value is not None:
                return value
    raise SystemExit(f"{path.name}: constant {name} not found")


def _splice(body: str, old: str, new: str, label: str) -> str:
    count = body.count(old)
    if count != 1:
        raise SystemExit(f"splice {label}: anchor occurs {count}x, need exactly 1")
    return body.replace(old, new)


# ── Splices (S1-S3) ─────────────────────────────────────────────────────────

_S1_OLD = (
    "Depth signal for synthesis (replaces any turn-count rule):\n"
    "You are ready to offer synthesis ONLY when the user has named all three of the "
    "following:\n"
    "1. At least one concrete energiser (a specific task, project, situation, or "
    "moment that lit them up — not \"I like helping people\").\n"
    "2. At least one concrete drain (a specific task, dynamic, or situation that "
    "depleted them).\n"
    "3. At least one specific constraint (location, lifestyle, financial, family, "
    "health, time horizon, etc.).\n"
    "Concrete AND indirect/paraphrased instances both count — the gate tests "
    "substance, not vocabulary. \"I miss when I could focus\" counts as an energiser. "
    "\"Context-switching kills me\" counts as a drain. \"Can't relocate because of my "
    "kids\" counts as a constraint. You do not need the user to use the words "
    "\"energiser\", \"drain\", or \"constraint\".\n"
    "Until all three are present, keep exploring the missing one. When all three are "
    "present, summarise what you've heard and ask if they're ready for your "
    "synthesis. Do not synthesise before that point."
)
_S1_NEW = (
    "Depth signal for synthesis (replaces any turn-count rule):\n"
    "You are ready to offer synthesis ONLY when the user has named all four of the "
    "following:\n"
    "1. At least one concrete energiser (a specific task, project, situation, or "
    "moment that lit them up — not \"I like helping people\").\n"
    "2. At least one concrete drain (a specific task, dynamic, or situation that "
    "depleted them).\n"
    "3. At least one specific constraint (location, lifestyle, financial, family, "
    "health, time horizon, etc.).\n"
    "4. At least one values trade-off they have weighed in their own words — "
    "something they want that costs them something else they want (e.g. \"more pay "
    "would mean more travel, and I won't give up the school pickups\"). You may test "
    "a hypothesised trade-off drawn from their top O*NET work values, but it is the "
    "USER naming or confirming the cost that satisfies this slot, not your "
    "hypothesis.\n"
    "Concrete AND indirect/paraphrased instances both count — the gate tests "
    "substance, not vocabulary. \"I miss when I could focus\" counts as an energiser. "
    "\"Context-switching kills me\" counts as a drain. \"Can't relocate because of my "
    "kids\" counts as a constraint. \"I'd love the lead role but not at the cost of "
    "my evenings\" counts as a trade-off. You do not need the user to use the words "
    "\"energiser\", \"drain\", \"constraint\", or \"trade-off\".\n"
    "Until all four are present, keep exploring the missing one. When all four are "
    "present, summarise what you've heard, then before synthesising run a brief "
    "felt-sense check in their own terms — e.g. \"when you hear that back, what "
    "happens — energy or dread?\" If the response signals flatness or dread toward "
    "everything on the table, treat that as data and keep exploring rather than "
    "synthesising. Otherwise, ask if they're ready for your synthesis. Do not "
    "synthesise before that point."
)

_S2_OLD = (
    "Depth-signal gate — CORRECT vs INCORRECT:\n"
    "- CORRECT: User has named an energiser (running the migration) and a drain "
    "(constant context-switching) but no constraint yet. You reflect both and ask "
    "what's true about their life outside work right now — surfacing the "
    "constraint. No synthesis yet.\n"
    "- INCORRECT: User has named an energiser and a drain. You offer synthesis "
    "(\"Based on what you've shared, here are two directions...\") without the "
    "constraint named. Two-of-three is not the gate."
)
_S2_NEW = (
    "Depth-signal gate — CORRECT vs INCORRECT:\n"
    "- CORRECT: User has named an energiser (running the migration), a drain "
    "(constant context-switching), and a constraint (can't relocate) but no values "
    "trade-off yet. You reflect all three and test one drawn from their top work "
    "values — \"sounds like Independence matters a lot; is there anything you'd "
    "have to give up to get more of it?\" — letting them name the cost. No "
    "synthesis yet.\n"
    "- INCORRECT: User has named an energiser, a drain, and a constraint. You offer "
    "synthesis (\"Based on what you've shared, here are two directions...\") without "
    "a values trade-off named, or you synthesise the moment all four slots appear "
    "without the felt-sense check. Three-of-four is not the gate, and a full gate "
    "without checking how the summary lands is not the gate either."
)

_S3_OLD = (
    "- System assembly (5 blocks, in order): (1) this base prompt, (2) "
    "ephemeral-cached strategy context with `<user_data>` envelopes, (3) coach "
    "memory (only if present for this account+context), (4) per-context addendum "
    "(only for `career_base` / `offer_decision` / `promotion` / `negotiation`), (5) "
    "language directive (only if interface_language ≠ en)."
)
_S3_NEW = (
    "- System assembly (6 blocks, in order): (1) this base prompt, (2) "
    "ephemeral-cached strategy context with `<user_data>` envelopes, (3) coach "
    "memory (only if present for this account+context), (4) per-context addendum "
    "(only for `career_base` / `offer_decision` / `promotion` / `negotiation`), (5) "
    "tone directive (only if the user set a session tone), (6) language directive "
    "(only if interface_language ≠ en)."
)

_SPLICES = [
    ("S1 four-slot depth gate + felt-sense check", _S1_OLD, _S1_NEW),
    ("S2 depth-gate exemplar", _S2_OLD, _S2_NEW),
    ("S3 six-block assembly line", _S3_OLD, _S3_NEW),
]

# Sections that must survive the splice byte-identical in both bodies.
# Note: the depth gate + exemplar are deliberately NOT here — they are
# the changed sections this time.
_INVARIANT_MARKERS = [
    "CORE PRINCIPLE — SCOPE asymmetric recall bias:",
    "CORE PRINCIPLE — FACTUAL CLAIMS asymmetric recall bias:",
    "CORE PRINCIPLE — CV HONESTY asymmetric recall bias:",
    "CORE PRINCIPLE — HARASSMENT asymmetric recall bias:",
    "SESSION CONTRACTING (ICF — Establishes and Maintains Agreements):",
    "Personality data weaving (use the strategy context):",
    "Commitment close (ICF — Facilitates Client Growth):",
    "Session closure:",
    "Memory usage (when a memory digest is present):",
    "STAGE SIGNAL — APPEND TO EVERY ASSISTANT TURN:",
]


def _section(body: str, start_marker: str) -> str:
    i = body.index(start_marker)
    j = body.find("\n\n", i)
    return body[i:j] if j != -1 else body[i:]


def main() -> None:
    prior = _extract_constant(SOURCE_0159, "_NEW_CONTENT")

    new = prior
    for label, old, replacement in _SPLICES:
        new = _splice(new, old, replacement, label)

    for marker in _INVARIANT_MARKERS:
        if _section(prior, marker) != _section(new, marker):
            raise SystemExit(f"invariant section changed: {marker!r}")
    tail_marker = "STAGE SIGNAL — APPEND TO EVERY ASSISTANT TURN:"
    if prior[prior.index(tail_marker):] != new[new.index(tail_marker):]:
        raise SystemExit("STAGE SIGNAL -> output-contract tail changed")

    prior_sha = hashlib.sha256(prior.encode("utf-8")).hexdigest()
    new_sha = hashlib.sha256(new.encode("utf-8")).hexdigest()

    TARGET.write_text(_MIGRATION_TEMPLATE.format(
        prior_sha=prior_sha,
        new_sha=new_sha,
        prior_literal=repr(prior),
        new_literal=repr(new),
    ), encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.name}")
    print(f"  _PRIOR_SHA256 = {prior_sha}")
    print(f"  _NEW_SHA256   = {new_sha}")


_MIGRATION_TEMPLATE = '''"""bump coach_system to v7 - depth-gate enrichment

Adds the values trade-off slot + felt-sense readiness check.

Revision ID: 0160
Revises: 0159
Create Date: 2026-06-10

Closes C-P1-5 from the coach deep-dive (docs/14-improvement-report.md):
the base depth gate measured breadth (energiser/drain/constraint), not
readiness — no values trade-off or felt-sense check despite work-values
data sitting in context, leaving the base context with the shallowest
gate in the stack (the offer_decision/promotion addenda REPLACE it with
richer gates). v7 adds a fourth gate slot — a values trade-off the USER
has weighed in their own words, testable from their top O*NET work
values but satisfied only by the user naming/confirming the cost — and
a felt-sense readiness check at the synthesis-offer step (deliberately
NOT a fifth slot, so the gate is enriched without being over-tightened).
Also fixes the drift 0159's docstring deferred here: PRODUCTION CONTEXT
now says 6 blocks including the B25 tone directive.

Shipped as its own migration (separate from v6) per the report's
inference: gate changes shift synthesis-trigger timing, and isolating
them keeps the `insufficient_depth` rate attributable in usage logs.
NOTE: v6 and v7 shipped the same day (2026-06-10), so the v6-soak
baseline is short — read the before/after with that caveat.

Prompt-engineer drafted, human-approved 2026-06-10 in-session. Built by
backend/scripts/_gen_coach_system_v7.py: three exactly-once splices
against 0159._NEW_CONTENT; the four CORE PRINCIPLE blocks, SESSION
CONTRACTING, Personality weaving, Commitment close, Session closure,
Memory usage, and the entire STAGE SIGNAL -> output-contract tail are
byte-identical to v6 by construction.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = {prior_sha}
  _NEW_CONTENT   sha256 = {new_sha}

Forward-only in production. Downgrade restores v6 from
prompt_template_versions, same shape as 0159."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0160"
down_revision: str | None = "0159"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_system"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper
# detection if either body diverges between build and apply.
_PRIOR_SHA256 = "{prior_sha}"
_NEW_SHA256 = "{new_sha}"

# v6 body exactly as 0159 installed it (chain guard:
# tests/migrations/test_chain_drift.py asserts this byte-equals
# 0159._NEW_CONTENT).
_PRIOR_CONTENT = {prior_literal}

# v7 body - generated from _PRIOR_CONTENT by
# scripts/_gen_coach_system_v7.py (human-approved splices).
_NEW_CONTENT = {new_literal}


def upgrade() -> None:
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(
            f"{{_KIND}}: _PRIOR_CONTENT sha256 mismatch "
            f"(expected {{_PRIOR_SHA256}}, got {{actual_prior}}). "
            "Migration source tampered with - resolve manually."
        )
    if actual_new != _NEW_SHA256:
        raise RuntimeError(
            f"{{_KIND}}: _NEW_CONTENT sha256 mismatch "
            f"(expected {{_NEW_SHA256}}, got {{actual_new}}). "
            "Migration source tampered with - resolve manually."
        )

    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {{"k": _KIND}},
    ).first()
    if row is None:
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{{_KIND}}: live content does not match the expected prior "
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
        {{"tid": template_id, "k": _KIND, "v": old_version, "c": old_content}},
    )

    new_version = old_version + 1
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {{"tid": template_id, "k": _KIND, "v": new_version, "c": _NEW_CONTENT}},
    )
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {{"c": _NEW_CONTENT, "v": new_version, "tid": template_id}},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {{"k": _KIND}},
    ).first()
    if row is None:
        return
    template_id, current_content, current_version = row

    if current_content != _NEW_CONTENT:
        raise RuntimeError(
            f"{{_KIND}}: live content does not match _NEW_CONTENT; "
            "downgrade cannot proceed."
        )

    prior_version = bind.execute(
        sa.text(
            "SELECT version FROM prompt_template_versions "
            "WHERE template_id = :tid AND content = :c "
            "ORDER BY version DESC LIMIT 1"
        ),
        {{"tid": template_id, "c": _PRIOR_CONTENT}},
    ).scalar()
    if prior_version is None:
        raise RuntimeError(
            f"{{_KIND}}: prior content missing from "
            "prompt_template_versions; downgrade cannot restore."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {{"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id}},
    )
    # Delete only the v7 archive row. The v6 archive row written by
    # upgrade() at old_version is intentionally preserved - it is the
    # historical record /admin/prompts version-history revert restores
    # from. Convention matches 0075-0159.
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {{"tid": template_id, "v": current_version}},
    )
'''


if __name__ == "__main__":
    sys.exit(main())
