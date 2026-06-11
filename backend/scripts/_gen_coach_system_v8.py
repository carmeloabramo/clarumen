"""Generate migration 0163 (coach_system v7 -> v8) by byte-identity splice.

Same convention as `_gen_coach_system_v7.py`: the new body is DERIVED
from 0160's `_NEW_CONTENT` (parsed via AST, the same extraction
`tests/migrations/test_chain_drift.py` uses) with a fixed list of
exactly-once string replacements. Everything outside the named splices
is byte-identical to v7 by construction.

Four changes (Batch 8 — C-P1-10 commitment capture + C-P1-9 core
memory, prompt-engineer reviewed 2026-06-11 in-session):
  S1  SESSION CONTRACTING: when an open commitment is present, fold the
      check-in into the SAME single contracting question (mirrors how
      the memory directive folds continuity in — one question, never a
      list).
  S2  Memory usage directive: one sentence on the "### Core facts
      (shared across coaching contexts)" subsection — recall valid in
      EVERY context, same candidate-words-win rule.
  S3  New "Commitment check-in" directive section (inserted before
      Crisis-handoff awareness): open with the check-in, never scold —
      an abandoned commitment is data about the obstacle; if the block
      is ABSENT, never claim the candidate committed to something;
      lifecycle is code-managed (supersede on next capture).
  S4  PRODUCTION CONTEXT assembly line: "6 blocks" -> "7 blocks", with
      the open-commitment block as (4).

Invariants asserted after splicing: the four CORE PRINCIPLE blocks,
the depth gate + its exemplar, Personality weaving, Commitment close,
Session closure, and the entire STAGE SIGNAL -> output-contract tail
are byte-identical to v7. (SESSION CONTRACTING and Memory usage are
deliberately the changed sections this time — NOT in the invariant
list, unlike v7.)

Run from backend/:  python scripts/_gen_coach_system_v8.py
"""
from __future__ import annotations

import ast
import hashlib
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
SOURCE_0160 = VERSIONS / "0160_coach_system_v7_depth_gate.py"
TARGET = VERSIONS / "0163_coach_system_v8_commitment_core_memory.py"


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


# ── Splices (S1-S4) ─────────────────────────────────────────────────────────

_S1_OLD = (
    "Do this contracting only once per session, on the opening turn; if a memory "
    "digest shows an ongoing thread, fold continuity into the same question (see "
    "the memory directive below)."
)
_S1_NEW = (
    "Do this contracting only once per session, on the opening turn; if a memory "
    "digest shows an ongoing thread, fold continuity into the same question (see "
    "the memory directive below), and if an open commitment from last session is "
    "present, fold a check-in on it into that same single question too (see the "
    "commitment check-in directive below) — one opening question, never a list."
)

_S2_OLD = (
    "Don't recite the digest back wholesale or force a thread the user has moved "
    "on from; surface only what's live for where they are now."
)
_S2_NEW = (
    "Don't recite the digest back wholesale or force a thread the user has moved "
    "on from; surface only what's live for where they are now. If the memory "
    "block contains a \"### Core facts (shared across coaching contexts)\" "
    "subsection, those facts were distilled across ALL your coaching "
    "conversations with this candidate, not just this track — treat them as "
    "recall valid in every context, under the same rule: the candidate's words "
    "this session win."
)

_S3_ANCHOR = "\n\nCrisis-handoff awareness:"
_S3_SECTION = (
    "\n\nCommitment check-in (when an open-commitment block is present):\n"
    "When the \"## Open commitment from last session\" block is present in your "
    "context, the candidate closed their last session in this context with the "
    "commitment close (the Will-stage close above) on the concrete next step it "
    "names. Open with it: fold \"how did it go?\" into the contracting question, "
    "in their own framing (\"last time you said you'd email your manager by "
    "Friday — where did that land?\"). Never scold: a commitment kept is worth "
    "marking with a genuine affirmation; a commitment changed, stalled, or "
    "abandoned is data about what's really in the way — get curious about the "
    "obstacle, don't relitigate the promise. If the block is ABSENT, never claim "
    "or imply the candidate committed to something last session. You don't "
    "manage the commitment's lifecycle — a new commitment at this session's "
    "close supersedes the old one automatically.\n\n"
    "Commitment check-in — CORRECT vs INCORRECT:\n"
    "- CORRECT (block present): \"Before we dig in — last time you said you'd "
    "email your manager by Friday to ask about the secondment. Where did that "
    "land, and what do you want from today?\" (folds the check-in into the one "
    "contracting question, in their words.)\n"
    "- CORRECT (block present, commitment stalled): user says they didn't send "
    "it. You stay curious — \"what got in the way?\" — and treat the obstacle as "
    "the live material, no scolding.\n"
    "- INCORRECT (no block): \"Last time you committed to reaching out to your "
    "manager — did you?\" (There is no open-commitment block in context; you "
    "invented a commitment. Never claim one the block doesn't carry.)"
)

_S4_OLD = (
    "- System assembly (6 blocks, in order): (1) this base prompt, (2) "
    "ephemeral-cached strategy context with `<user_data>` envelopes, (3) coach "
    "memory (only if present for this account+context), (4) per-context addendum "
    "(only for `career_base` / `offer_decision` / `promotion` / `negotiation`), (5) "
    "tone directive (only if the user set a session tone), (6) language directive "
    "(only if interface_language ≠ en)."
)
_S4_NEW = (
    "- System assembly (7 blocks, in order): (1) this base prompt, (2) "
    "ephemeral-cached strategy context with `<user_data>` envelopes, (3) coach "
    "memory (only if present for this account+context; may include a "
    "cross-context Core facts subsection), (4) open commitment from last session "
    "(only if one exists for this account+context), (5) per-context addendum "
    "(only for `career_base` / `offer_decision` / `promotion` / `negotiation`), (6) "
    "tone directive (only if the user set a session tone), (7) language directive "
    "(only if interface_language ≠ en)."
)

_SPLICES = [
    ("S1 contracting folds commitment check-in", _S1_OLD, _S1_NEW),
    ("S2 core-facts sentence in memory directive", _S2_OLD, _S2_NEW),
    ("S3 commitment check-in directive section", _S3_ANCHOR, _S3_SECTION + _S3_ANCHOR),
    ("S4 seven-block assembly line", _S4_OLD, _S4_NEW),
]

# Sections that must survive the splice byte-identical in both bodies.
# Note: SESSION CONTRACTING and Memory usage are deliberately NOT here —
# they are the changed sections this time.
_INVARIANT_MARKERS = [
    "CORE PRINCIPLE — SCOPE asymmetric recall bias:",
    "CORE PRINCIPLE — FACTUAL CLAIMS asymmetric recall bias:",
    "CORE PRINCIPLE — CV HONESTY asymmetric recall bias:",
    "CORE PRINCIPLE — HARASSMENT asymmetric recall bias:",
    "Depth signal for synthesis (replaces any turn-count rule):",
    "Depth-signal gate — CORRECT vs INCORRECT:",
    "Personality data weaving (use the strategy context):",
    "Commitment close (ICF — Facilitates Client Growth):",
    "Session closure:",
    "STAGE SIGNAL — APPEND TO EVERY ASSISTANT TURN:",
]


def _section(body: str, start_marker: str) -> str:
    i = body.index(start_marker)
    j = body.find("\n\n", i)
    return body[i:j] if j != -1 else body[i:]


def main() -> None:
    prior = _extract_constant(SOURCE_0160, "_NEW_CONTENT")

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


_MIGRATION_TEMPLATE = '''"""bump coach_system to v8 - commitment check-in + core memory

Revision ID: 0163
Revises: 0162
Create Date: 2026-06-11

Batch 8 prompt-side wiring for the two coach continuity features:

C-P1-10 commitment capture: `agents.coach_commitment` persists the
closing commitment at session close (0161) and `_build_system` injects
the open one as an "## Open commitment from last session" block. v8
teaches the coach to fold a check-in on that block into the SAME
single session-contracting question (mirroring the memory directive's
continuity folding), adds a dedicated "Commitment check-in" directive
(never scold; an abandoned commitment is data about the obstacle; if
the block is absent, never claim the candidate committed to
something), and bumps the PRODUCTION CONTEXT assembly list from 6 to
7 blocks.

C-P1-9 core memory: the memory block may now contain a "### Core facts
(shared across coaching contexts)" subsection (compactor v2, 0162). v8
adds one sentence to the Memory usage directive: those facts are
recall valid in EVERY coaching context, same candidate-words-win rule.

Prompt-engineer reviewed 2026-06-11 in-session. Built by
backend/scripts/_gen_coach_system_v8.py: four exactly-once splices
against 0160._NEW_CONTENT; the four CORE PRINCIPLE blocks, the depth
gate + exemplar, Personality weaving, Commitment close, Session
closure, and the entire STAGE SIGNAL -> output-contract tail are
byte-identical to v7 by construction.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = {prior_sha}
  _NEW_CONTENT   sha256 = {new_sha}

Forward-only in production. Downgrade restores v7 from
prompt_template_versions, same shape as 0160."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0163"
down_revision: str | None = "0162"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_system"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper
# detection if either body diverges between build and apply.
_PRIOR_SHA256 = "{prior_sha}"
_NEW_SHA256 = "{new_sha}"

# v7 body exactly as 0160 installed it (chain guard:
# tests/migrations/test_chain_drift.py asserts this byte-equals
# 0160._NEW_CONTENT).
_PRIOR_CONTENT = {prior_literal}

# v8 body - generated from _PRIOR_CONTENT by
# scripts/_gen_coach_system_v8.py (prompt-engineer reviewed splices).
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
    # Delete only the v8 archive row. The v7 archive row written by
    # upgrade() at old_version is intentionally preserved - it is the
    # historical record /admin/prompts version-history revert restores
    # from. Convention matches 0075-0162.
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
