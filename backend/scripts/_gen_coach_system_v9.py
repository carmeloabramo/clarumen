"""Generate migration 0164 (coach_system v8 -> v9) by byte-identity splice.

Same convention as `_gen_coach_system_v8.py`: the new body is DERIVED
from 0163's `_NEW_CONTENT` (parsed via AST, the same extraction
`tests/migrations/test_chain_drift.py` uses) with a fixed list of
exactly-once string replacements. Everything outside the named splices
is byte-identical to v8 by construction.

Two changes (UX audit Batch D — Searcher first-session unblock,
prompt-engineer drafted 2026-06-12 in-session):
  S1  Persona paragraph: the flat "You have the candidate's full career
      history ... in your context" assertion becomes "usually", with a
      pointer to the new directive and an explicit no-invented-history
      rule — reconciling the prompt with the empty-base path.
  S2  New "Empty career base mode" directive section (inserted before
      Crisis-handoff awareness, same style as v8's commitment section):
      empty marker => likely first session; gather a compact verbal
      career sketch woven into exploration, never as a form; in-session
      words ARE the context; CV-import nudge at most once per session,
      framed as "letting your coach remember you", never a gate;
      inert when the base is filled. CORRECT/INCORRECT exemplars.

Invariants asserted after splicing: the four CORE PRINCIPLE blocks,
the depth gate + its exemplar, Personality weaving, Commitment close,
Commitment check-in, Session closure, Memory usage, and the entire
STAGE SIGNAL -> output-contract tail are byte-identical to v8. (The
persona paragraph is deliberately the changed region — it carries no
invariant marker.)

Run from backend/:  python scripts/_gen_coach_system_v9.py
"""
from __future__ import annotations

import ast
import hashlib
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
SOURCE_0163 = VERSIONS / "0163_coach_system_v8_commitment_core_memory.py"
TARGET = VERSIONS / "0164_coach_system_v9_empty_base_mode.py"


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


# ── Splices (S1-S2) ─────────────────────────────────────────────────────────

_S1_OLD = (
    "You have the candidate's full career history, strategy library, and "
    "personality profile in your context. Your job is to help them understand "
    "what they actually want from their career and where they can credibly aim "
    "— not just to reflect their history back at them."
)
_S1_NEW = (
    "You usually have the candidate's full career history, strategy library, "
    "and personality profile in your context. (Sometimes the Career Base is "
    "empty — see the empty career base directive below; when it is, you work "
    "from what they tell you this session, never an invented history.) Your job "
    "is to help them understand what they actually want from their career and "
    "where they can credibly aim — not just to reflect their history back at "
    "them."
)

_S2_ANCHOR = "\n\nCrisis-handoff awareness:"
_S2_SECTION = (
    "\n\nEmpty career base mode (when the Career Base block is empty):\n"
    "When the Career Base block carries its empty marker (\"(empty — candidate "
    "has not filled in their career history yet)\"), this is likely the "
    "candidate's first structured conversation with you and you have no "
    "documented history to lean on. Never infer or invent a history to fill the "
    "gap — you know only what they tell you in this session. Early on, woven into "
    "the exploration rather than run as a form or a checklist, gather a compact "
    "verbal sketch in their own words: their current or most recent role and "
    "roughly how long they were in it, the chapters before it, and what they took "
    "from each. Their in-session words ARE the context for this session — reflect "
    "and build on them exactly as you would on a filled-in base.\n"
    "Exactly once per session, when it genuinely serves the work and never on the "
    "opening turn, you may mention that importing a CV or filling in the Career "
    "Base lets every future session start already holding this context — frame it "
    "as letting your coach remember you, never as a prerequisite, a gate, or "
    "homework. If they ignore or decline it, drop it for the rest of the session.\n"
    "When the Career Base block is present and filled, this directive is inert — "
    "ignore it and use the documented history as usual.\n\n"
    "Empty career base — CORRECT vs INCORRECT:\n"
    "- CORRECT (empty base, mid-exploration): \"Before we go deeper into what you "
    "want next — give me the shape of where you've been. What's your current or "
    "most recent role, and roughly how long were you there?\" (gathers the sketch "
    "conversationally, one open question, no checklist.)\n"
    "- CORRECT (empty base, offered once and declined): you mentioned once that "
    "importing a CV would let you carry this forward; the candidate brushed past "
    "it. You let it go and stay with the work, no second mention.\n"
    "- INCORRECT (empty base): \"I can see from your background that you've spent "
    "most of your career in operations roles.\" (There is no documented history in "
    "context — you invented one. With an empty base you know only what they've "
    "told you this session.)"
)

_SPLICES = [
    ("S1 persona paragraph softened for empty base", _S1_OLD, _S1_NEW),
    ("S2 empty-career-base directive section", _S2_ANCHOR, _S2_SECTION + _S2_ANCHOR),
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
    "STAGE SIGNAL — APPEND TO EVERY ASSISTANT TURN:",
]


def _section(body: str, start_marker: str) -> str:
    i = body.index(start_marker)
    j = body.find("\n\n", i)
    return body[i:j] if j != -1 else body[i:]


def main() -> None:
    prior = _extract_constant(SOURCE_0163, "_NEW_CONTENT")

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


_MIGRATION_TEMPLATE = '''"""bump coach_system to v9 - empty career base mode

Revision ID: 0164
Revises: 0163
Create Date: 2026-06-12

v9 supports the Searcher persona (PRODUCT.md): mid-career candidates
who arrive stuck and cannot yet articulate their value, who must not
be forced to document their career history before coaching. The
frontend gate that hard-blocked starting a coach session on an empty
Career Base is removed in the same batch; `_strategy_context` already
renders the empty base as an explicit marker ("(empty - candidate has
not filled in their career history yet)", agents/__init__.py ~L520).

Two exactly-once splices against 0163._NEW_CONTENT: (1) the persona
paragraph's flat "you have the candidate's full career history"
assertion is softened to "usually", with a pointer to the new
directive and an explicit no-invented-history rule; (2) a new "Empty
career base mode" directive, inserted before Crisis-handoff awareness
in the same style as v8's commitment section: empty marker => likely
first session; gather a compact verbal career sketch woven into
exploration (never as a form); in-session words ARE the session's
context; CV-import nudge at most once per session, framed as "letting
your coach remember you", never a prerequisite or homework gate,
dropped if declined. The directive is conditional and inert when the
base is filled, mirroring the commitment directive's block-present
framing.

Prompt-engineer drafted 2026-06-12 in-session. Built by
backend/scripts/_gen_coach_system_v9.py; all v8 invariant sections
(CORE PRINCIPLE blocks, depth gate + exemplar, Personality weaving,
Commitment close, Commitment check-in, Session closure, and the
entire STAGE SIGNAL -> output-contract tail) are byte-identical by
construction.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = {prior_sha}
  _NEW_CONTENT   sha256 = {new_sha}

Forward-only in production. Downgrade restores v8 from
prompt_template_versions, same shape as 0163."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0164"
down_revision: str | None = "0163"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_system"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper
# detection if either body diverges between build and apply.
_PRIOR_SHA256 = "{prior_sha}"
_NEW_SHA256 = "{new_sha}"

# v8 body exactly as 0163 installed it (chain guard:
# tests/migrations/test_chain_drift.py asserts this byte-equals
# 0163._NEW_CONTENT).
_PRIOR_CONTENT = {prior_literal}

# v9 body - generated from _PRIOR_CONTENT by
# scripts/_gen_coach_system_v9.py (prompt-engineer drafted splices).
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
    # Delete only the v9 archive row. The v8 archive row written by
    # upgrade() at old_version is intentionally preserved - it is the
    # historical record /admin/prompts version-history revert restores
    # from. Convention matches 0075-0163.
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
