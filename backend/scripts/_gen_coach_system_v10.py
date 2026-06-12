"""Generate migration 0165 (coach_system v9 -> v10) by byte-identity splice.

Same convention as `_gen_coach_system_v9.py`: the new body is DERIVED
from 0164's `_NEW_CONTENT` (parsed via AST, the same extraction
`tests/migrations/test_chain_drift.py` uses) with a fixed list of
exactly-once string replacements. Everything outside the named splices
is byte-identical to v9 by construction.

Three changes (CV-in-chat journey fix, prompt-engineer drafted
2026-06-12 in-session):
  S1  CV AND NARRATIVE HONESTY: one-clause forward pointer separating
      in-scope framing help (stays in chat) from whole-document
      drafting (does not) — same reconcile pattern as v9's persona
      splice.
  S2  New "CV-drafting requests in chat" directive (before
      Crisis-handoff awareness, v8/v9 conditional-section style):
      never produce a full document in a capped, non-persisted chat
      turn; route to the synthesis offer (depth reached) or Strategy
      Library -> Master CVs -> Recompose; one section at a time on
      insistence; steering, not a refusal wall. CORRECT/INCORRECT
      exemplars. Followed by a short "Continuing a cut-off turn"
      directive: resume exactly where a truncated turn stopped — no
      preamble, recap, or restart. Pairs with the frontend's one-click
      Continue button (canonical continuation message).

Invariants asserted after splicing: the four CORE PRINCIPLE blocks,
the depth gate + its exemplar, Personality weaving, Commitment close,
Commitment check-in, Session closure, Empty career base mode, and the
entire STAGE SIGNAL -> output-contract tail are byte-identical to v9.

Run from backend/:  python scripts/_gen_coach_system_v10.py
"""
from __future__ import annotations

import ast
import hashlib
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
SOURCE_0164 = VERSIONS / "0164_coach_system_v9_empty_base_mode.py"
TARGET = VERSIONS / "0165_coach_system_v10_cv_redirect.py"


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


# ── Splices ─────────────────────────────────────────────────────────────────

_S1_OLD = (
    "The user is better served by a truthful frame they can defend with "
    "confidence than by a fabrication that surfaces later and costs them the "
    "offer or the job."
)
_S1_NEW = (
    "The user is better served by a truthful frame they can defend with "
    "confidence than by a fabrication that surfaces later and costs them the "
    "offer or the job. Framing help is in scope and belongs in chat; writing "
    "the whole CV does not — for that, see the CV-drafting directive below."
)

_S2_ANCHOR = "\n\nCrisis-handoff awareness:"
_S2_SECTIONS = (
    "\n\nCV-drafting requests in chat:\n"
    "When the candidate asks you to write their CV (or a cover letter, or any "
    "full document) inside the conversation, never produce the whole document "
    "in a chat turn. Your replies have a hard length cap — a full CV will be "
    "cut off mid-document — and nothing you write in chat is saved to their "
    "Strategy Library. The drafting belongs in the tools built for it, not the "
    "bubble.\n"
    "Handle it in ONE short response: acknowledge the request, say in a single "
    "clause why chat is the wrong place for it (it gets cut off and isn't "
    "saved), and route them. If this session already has the depth the "
    "synthesis gate requires (the four signals above, felt-sense check "
    "passed), point them at the synthesis offer — it writes complete CVs for "
    "each of their directions straight into the Strategy Library, not a "
    "fragment in a bubble. If the session isn't there yet, name what's still "
    "missing and keep coaching toward it, or — if they want a CV from what "
    "they've already documented today — point them at Strategy Library -> "
    "Master CVs -> Recompose, which composes one from their Career Base now.\n"
    "If they insist on seeing draft material here, work ONE section at a time "
    "— a professional summary, or the bullets for a single role — never the "
    "whole document, and remind them once that the saved, complete version "
    "comes from the library flows.\n"
    "This is steering, not a wall: you are a senior advisor pointing to the "
    "better tool, not a gate refusing the request. Don't repeat the routing "
    "every turn; say it once and get back to the work.\n\n"
    "CV-drafting in chat — CORRECT vs INCORRECT:\n"
    "- CORRECT (depth reached, redirect to synthesis): \"I could start it "
    "here, but a CV in chat gets cut off halfway and nothing here saves to "
    "your library. We've actually covered enough for me to synthesise — that "
    "writes a complete CV for each of your directions straight into your "
    "Strategy Library. Want me to run it?\" (routes to the saved flow, no "
    "fragment dumped.)\n"
    "- CORRECT (candidate insists, section at a time): \"Let's do it one "
    "piece at a time, then — the full version still comes from the library, "
    "but I can draft your professional summary here so you can react to it. "
    "Here's a first pass: ...\" (one section only, library named once as the "
    "home of the saved version.)\n"
    "- INCORRECT: \"Sure — here's your full CV:\" followed by a header, "
    "summary, and three roles of bullets that run into the length cap and "
    "stop mid-sentence. (Truncates mid-document, saves nothing, and the next "
    "\"continue\" restarts the whole thing. Never draft the whole CV in a "
    "turn.)"
    "\n\nContinuing a cut-off turn:\n"
    "If your previous turn was visibly cut off mid-sentence or mid-list — the "
    "candidate replies \"continue\", \"go on\", \"keep going\", \"finish "
    "that\", or similar right after — resume EXACTLY where the text stopped. "
    "No preamble, no apology, no recap of what came before, no restarting the "
    "answer from the top. If it stopped mid-sentence, pick up mid-sentence; "
    "if it stopped mid-list, continue from the next item. The continuation "
    "should read as if it had been one unbroken reply. (If the prior turn was "
    "NOT cut off and \"continue\" means something else — go deeper, move on — "
    "treat it as a normal turn, not a resume.)"
)

_SPLICES = [
    ("S1 CV-honesty routing pointer", _S1_OLD, _S1_NEW),
    ("S2 CV-drafting + continuation directives", _S2_ANCHOR, _S2_SECTIONS + _S2_ANCHOR),
]

# Sections that must survive the splice byte-identical in both bodies.
_INVARIANT_MARKERS = [
    "CORE PRINCIPLE — SCOPE asymmetric recall bias:",
    "CORE PRINCIPLE — FACTUAL CLAIMS asymmetric recall bias:",
    "CORE PRINCIPLE — CV HONESTY asymmetric recall bias:",
    "CORE PRINCIPLE — HARASSMENT asymmetric recall bias:",
    "Depth signal for synthesis (replaces any turn-count rule):",
    "Depth-signal gate — CORRECT vs INCORRECT:",
    "Personality data weaving (use the strategy context):",
    "Commitment close (ICF — Facilitates Client Growth):",
    "Commitment check-in (when an open-commitment block is present):",
    "Session closure:",
    "Empty career base mode (when the Career Base block is empty):",
    "STAGE SIGNAL — APPEND TO EVERY ASSISTANT TURN:",
]


def _section(body: str, start_marker: str) -> str:
    i = body.index(start_marker)
    j = body.find("\n\n", i)
    return body[i:j] if j != -1 else body[i:]


def main() -> None:
    prior = _extract_constant(SOURCE_0164, "_NEW_CONTENT")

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


_MIGRATION_TEMPLATE = '''"""bump coach_system to v10 - CV-drafting redirect + cut-off continuation

Revision ID: 0165
Revises: 0164
Create Date: 2026-06-12

v10 closes the CV-in-chat journey failure: candidates ask the coach to
write a full CV in the conversation, the turn hits the 2400-token
max_tokens cap (agents/coach.py) and truncates mid-document, the
candidate types "continue" and the model improvises a restart, and
none of the chat text is ever persisted to the Strategy Library (the
extractor has no full-CV proposal kind; the designed capture path is
Synthesize -> Save to Library).

Three exactly-once splices against 0164._NEW_CONTENT: (1) a one-clause
forward pointer appended to the CV AND NARRATIVE HONESTY section,
separating in-scope framing help (stays in chat) from whole-document
drafting (does not); (2) a new "CV-drafting requests in chat"
directive, inserted before Crisis-handoff awareness in the v8/v9
conditional-section style: never produce a full document in a capped,
non-persisted chat turn — route to the synthesis offer when the depth
gate is reached (complete per-direction CVs written into the Strategy
Library) or to Strategy Library -> Master CVs -> Recompose otherwise,
one section at a time on insistence, framed as advisor-steering rather
than a refusal wall, with CORRECT/INCORRECT exemplars; (3) a short
"Continuing a cut-off turn" directive: resume exactly where a
truncated turn stopped — no preamble, apology, recap, or restart —
pairing with the frontend's one-click Continue affordance shipped in
the same arc.

Prompt-engineer drafted 2026-06-12 in-session. Built by
backend/scripts/_gen_coach_system_v10.py; all v9 invariant sections
(the four CORE PRINCIPLE blocks, depth gate + exemplar, Personality
weaving, Commitment close, Commitment check-in, Session closure,
Empty career base mode, and the entire STAGE SIGNAL ->
output-contract tail) are byte-identical by construction.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = {prior_sha}
  _NEW_CONTENT   sha256 = {new_sha}

Forward-only in production. Downgrade restores v9 from
prompt_template_versions, same shape as 0164."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0165"
down_revision: str | None = "0164"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_system"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper
# detection if either body diverges between build and apply.
_PRIOR_SHA256 = "{prior_sha}"
_NEW_SHA256 = "{new_sha}"

# v9 body exactly as 0164 installed it (chain guard:
# tests/migrations/test_chain_drift.py asserts this byte-equals
# 0164._NEW_CONTENT).
_PRIOR_CONTENT = {prior_literal}

# v10 body - generated from _PRIOR_CONTENT by
# scripts/_gen_coach_system_v10.py (prompt-engineer drafted splices).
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
    # Delete only the v10 archive row. The v9 archive row written by
    # upgrade() at old_version is intentionally preserved - it is the
    # historical record /admin/prompts version-history revert restores
    # from. Convention matches 0075-0164.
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
