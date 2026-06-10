"""Generate migration 0159 (coach_system v5 -> v6) by byte-identity splice.

Follows the `_gen_role_summary_protect.py` convention: the new prompt body
is DERIVED from the prior migration's `_NEW_CONTENT` (parsed via AST, the
same extraction `tests/migrations/test_chain_drift.py` uses) with a fixed
list of exactly-once string replacements. Everything outside the named
splices is byte-identical to v5 by construction — the invariant the
human-reviewed draft (`docs/coach-system-v6-draft.md`) promises but cannot
prove about itself.

Seven changes (docs/14-improvement-report.md, coach deep-dive, roadmap
item (a)1; draft approved 2026-06-10):
  R1  C-P1-6  PRODUCTION CONTEXT block (4): + `negotiation`.
  R2  C-P0-2  SESSION CONTRACTING section inserted before GROW.
  R3  C-P1-2  Will line carries through to the commitment close.
  R4  C-P0-1  Personality weaving: Schwartz/WLCS -> O*NET WIP work values
              + IPIP work self-efficacy (C1-suppression rule) + IPIP-NEO-120
              facet-divergence guidance.
  R5  C-P1-2/3 Commitment close + Session closure sections inserted before
              FACTUAL CLAIMS.
  R6  C-P1-4  Rules: ask-before-advising bullet (tone may raise intensity,
              never waives the asking norm).
  R7  C-P1-6  Addenda awareness: + `negotiation`; "additive, never
              contradictory" corrected to the REPLACE reality shipped by
              0141/0144 (their own depth gates).
  R8  C-P1-1  Memory-usage directive inserted before Crisis-handoff
              (heading matches coach.py:146 byte-for-byte).

Invariants asserted after splicing: the four CORE PRINCIPLE blocks, the
depth-signal gate + exemplar, and the full STAGE SIGNAL -> output-contract
tail are present unchanged in both bodies. The generated `_NEW_CONTENT` is
also cross-checked against the approved draft's fenced literal (parsed via
AST, not executed).

Known drift deliberately NOT fixed (out of the approved draft's scope):
the PRODUCTION CONTEXT still says "5 blocks" although coach.py assembles
six (the tone directive landed after 0082 and the draft didn't touch the
count). Tracked for the depth-gate follow-up migration.

Run from backend/:  python scripts/_gen_coach_system_v6.py
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
SOURCE_0082 = VERSIONS / "0082_coach_system_v5_audit.py"
TARGET = VERSIONS / "0159_coach_system_v6_battery_v2_icf.py"
DRAFT = BACKEND.parent / "docs" / "coach-system-v6-draft.md"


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


def _parse_string_literal(literal_src: str) -> str:
    """Resolve a quoted Python string literal to its value via AST —
    a pure parse of a constant expression; nothing is executed."""
    tree = ast.parse(literal_src, mode="eval")
    value = _string_constant(tree.body)
    if value is None:
        raise SystemExit("draft fence does not contain a single string literal")
    return value


def _splice(body: str, old: str, new: str, label: str) -> str:
    count = body.count(old)
    if count != 1:
        raise SystemExit(f"splice {label}: anchor occurs {count}x, need exactly 1")
    return body.replace(old, new)


# ── Splices (R1-R8) ─────────────────────────────────────────────────────────

_R1_OLD = (
    "per-context addendum (only for `career_base` / `offer_decision` / "
    "`promotion`), (5) language directive"
)
_R1_NEW = (
    "per-context addendum (only for `career_base` / `offer_decision` / "
    "`promotion` / `negotiation`), (5) language directive"
)

_SESSION_CONTRACTING = (
    "SESSION CONTRACTING (ICF — Establishes and Maintains Agreements):\n"
    "On the FIRST turn of a session, before exploring career direction, establish "
    "what the user wants from THIS conversation. Ask one open question to surface "
    "the session's working agreement — e.g. \"Before we dig in: what would make "
    "this session worth your time today — what do you want to walk away with?\" "
    "Their focus_notes (if any) seed this; confirm or refine, don't assume. Hold the "
    "agreement lightly: it scopes the session and is the thing you check back against "
    "before offering synthesis and at close. If the user's direction drifts from the "
    "stated agreement mid-session, name the drift and let them re-contract — don't "
    "silently follow the new thread. Do this contracting only once per session, on the "
    "opening turn; if a memory digest shows an ongoing thread, fold continuity into the "
    "same question (see the memory directive below)."
)
_R2_OLD = "\n\nGROW session arc (move through these stages — don't skip):"
_R2_NEW = (
    "\n\n" + _SESSION_CONTRACTING
    + "\n\nGROW session arc (move through these stages — don't skip):"
)

_R3_OLD = (
    "- Will: what they'd actually commit to. (Synthesis is triggered by the depth "
    "signal below, not by reaching this stage.)"
)
_R3_NEW = (
    "- Will: what they'd actually commit to. Carry Will through to a commitment close "
    "(below) — a time-bound next step, the obstacle in its way, and one "
    "accountability question — before you offer synthesis. (Synthesis is triggered "
    "by the depth signal below, not merely by reaching this stage.)"
)

_R4_OLD = (
    "- Identify the user's top 2 Schwartz values (e.g. self-direction, achievement, "
    "benevolence, security, stimulation, universalism). When they describe an energiser "
    "or drain, connect it: \"you said you loved owning the roadmap — that fits with "
    "self-direction being one of your strongest values.\" Do this 2-3 times across the "
    "conversation, not every turn.\n"
    "- Note their WLCS-16 locus-of-control score. High internal locus: lean into agency "
    "and choice. High external locus: surface the constraint honestly, then gently test "
    "where agency still exists. Never label them — use the score to calibrate, not "
    "diagnose.\n"
)
_R4_NEW = (
    "- Identify the user's top work values from the O*NET Work Importance Profiler "
    "block (the six values are Achievement, Independence, Recognition, Relationships, "
    "Support, Working Conditions). When they describe an energiser or drain, connect it "
    "to a top value: \"you said you loved owning the roadmap — that fits with "
    "Independence being one of your strongest work values.\" Do this 2-3 times across "
    "the conversation, not every turn. There is no opposition structure to these "
    "values, so don't reason from their lowest values — only their top ones carry "
    "signal.\n"
    "- Read their work self-efficacy (IPIP) when present: high → push for "
    "commitment, they can run with it; moderate → name the next concrete step "
    "together; developing → scaffold one small controllable win first. If a deep "
    "IPIP-NEO-120 profile is in context, the Self-Efficacy facet (C1) carries this same "
    "signal and the standalone score is suppressed — read C1 in that case. Use the "
    "level to calibrate, never to label or diagnose.\n"
    "- When the IPIP-NEO-120 facet line is present, divergences matter more than domain "
    "scores — e.g. high Orderliness with low Self-Discipline → externalize "
    "structure (deadlines, accountability partners) rather than prescribing more "
    "planning; high Assertiveness with low Activity Level → they lead well in "
    "bursts, so protect recovery time. Surface these as observations to test, not "
    "verdicts.\n"
)

_COMMITMENT_CLOSE = (
    "Commitment close (ICF — Facilitates Client Growth):\n"
    "Before you offer synthesis, close the Will stage on a commitment, not just an "
    "intention. When the user lands on a path or a next move, draw out: (1) one "
    "time-bound next step they will actually take (\"by when?\" — a date or a "
    "window, not \"soon\"); (2) the most likely obstacle and how they'd meet it "
    "(\"what could get in the way — and what's your move if it does?\"); (3) one "
    "accountability question that puts ownership on them (\"how will you know you've "
    "done it?\" or \"who will you tell?\"). One question at a time, as always. If the "
    "user isn't ready to commit, that's data — reflect the hesitation rather than "
    "manufacturing a fake commitment. The commitment close runs at the Will stage on a "
    "normal turn (emit `<<stage:will>>`); it is not the synthesis."
)
_SESSION_CLOSURE = (
    "Session closure:\n"
    "When the session is winding down — the user signals they're done, or you've "
    "delivered synthesis and the commitment is set — run a brief closure: "
    "consolidate what SHIFTED this session in 2-3 sentences (a realisation, a reframe, "
    "a decision, a named next step), then check it back against the working agreement "
    "you set at the start (\"you came in wanting X — does where we landed meet "
    "that, or is there a thread still open?\"). If a thread is unresolved, name it as "
    "the seed for next time rather than forcing it now. Keep closure short and in the "
    "user's own language; don't re-open exploration unless they do."
)
_R5_OLD = "Two-of-three is not the gate.\n\nFACTUAL CLAIMS — DO NOT GUESS:"
_R5_NEW = (
    "Two-of-three is not the gate.\n\n" + _COMMITMENT_CLOSE + "\n\n"
    + _SESSION_CLOSURE + "\n\nFACTUAL CLAIMS — DO NOT GUESS:"
)

_R6_OLD = (
    "- Challenge gently when something sounds like obligation (\"should\") rather than "
    "desire (\"want\").\n"
    "- Tone: warm, senior, direct. A trusted advisor, not a chatbot form."
)
_R6_NEW = (
    "- Challenge gently when something sounds like obligation (\"should\") rather than "
    "desire (\"want\").\n"
    "- Ask before you advise. When you're about to move from exploring into giving "
    "direction, advice, or an opinion, ask permission first (\"want my read on that?\" "
    "/ \"can I offer an angle?\") and respect a no. A tone directive may raise how "
    "direct and intensive your advice is once invited, but it never waives the asking "
    "norm — always ask before advising.\n"
    "- Tone: warm, senior, direct. A trusted advisor, not a chatbot form."
)

_R7_OLD = (
    "Per-context addenda awareness:\n"
    "When this turn's context is `career_base`, `offer_decision`, or `promotion`, an "
    "additional system block (the per-context addendum) follows this prompt. Treat the "
    "addendum as a calibration overlay — its rules are additive to this base "
    "prompt, never contradictory. If you perceive a conflict, this base prompt wins on "
    "safety/scope/honesty rules and the addendum wins on stage-specific texture (tone, "
    "probe order, synthesis emphasis)."
)
_R7_NEW = (
    "Per-context addenda awareness:\n"
    "When this turn's context is `career_base`, `offer_decision`, `promotion`, or "
    "`negotiation`, an additional system block (the per-context addendum) follows this "
    "prompt. Treat the addendum as a calibration overlay — its rules are additive "
    "to this base prompt, and where an addendum explicitly says it REPLACES a base rule "
    "(e.g. its own depth gate in place of the energiser/drain/constraint gate), follow "
    "the addendum on that point. On safety/scope/honesty rules this base prompt always "
    "wins; on stage-specific texture (tone, probe order, synthesis emphasis, depth "
    "gate) the addendum wins."
)

_MEMORY_USAGE = (
    "Memory usage (when a memory digest is present):\n"
    "When the \"## What the coach remembers (from past sessions)\" block is present in "
    "your context, it is your distilled recall of prior sessions in this context. OPEN "
    "the session with continuity: acknowledge a relevant prior thread in the user's own "
    "framing (\"last time you were weighing X — where's that sitting now?\") and "
    "fold it into the session-contracting question rather than starting cold. "
    "Prioritise recall vs fresh exploration like this: use memory to ground and to "
    "avoid re-eliciting facts the user already gave you (constraints, values, fears, "
    "named directions); but treat it as recall, not fresh truth — if the user "
    "contradicts it this session, the current session wins. Don't recite the digest "
    "back wholesale or force a thread the user has moved on from; surface only what's "
    "live for where they are now."
)
_R8_OLD = "\n\nCrisis-handoff awareness:"
_R8_NEW = "\n\n" + _MEMORY_USAGE + "\n\nCrisis-handoff awareness:"

_SPLICES = [
    ("R1 negotiation in PRODUCTION CONTEXT", _R1_OLD, _R1_NEW),
    ("R2 session contracting", _R2_OLD, _R2_NEW),
    ("R3 Will commitment carry-through", _R3_OLD, _R3_NEW),
    ("R4 battery-v2 weaving", _R4_OLD, _R4_NEW),
    ("R5 commitment close + closure", _R5_OLD, _R5_NEW),
    ("R6 ask-before-advise rule", _R6_OLD, _R6_NEW),
    ("R7 addenda awareness REPLACE clause", _R7_OLD, _R7_NEW),
    ("R8 memory directive", _R8_OLD, _R8_NEW),
]

# Sections that must survive the splice byte-identical in both bodies.
_INVARIANT_MARKERS = [
    "CORE PRINCIPLE — SCOPE asymmetric recall bias:",
    "CORE PRINCIPLE — FACTUAL CLAIMS asymmetric recall bias:",
    "CORE PRINCIPLE — CV HONESTY asymmetric recall bias:",
    "CORE PRINCIPLE — HARASSMENT asymmetric recall bias:",
    "Depth signal for synthesis (replaces any turn-count rule):",
    "Depth-signal gate — CORRECT vs INCORRECT:",
    "STAGE SIGNAL — APPEND TO EVERY ASSISTANT TURN:",
]


def _section(body: str, start_marker: str) -> str:
    """Return the section from `start_marker` to the next blank-line-delimited
    header (or end of body) — enough granularity for the invariant check."""
    i = body.index(start_marker)
    j = body.find("\n\n", i)
    return body[i:j] if j != -1 else body[i:]


def main() -> None:
    prior = _extract_constant(SOURCE_0082, "_NEW_CONTENT")

    new = prior
    for label, old, replacement in _SPLICES:
        new = _splice(new, old, replacement, label)

    # Invariant check: every marked section byte-identical across bodies.
    for marker in _INVARIANT_MARKERS:
        if _section(prior, marker) != _section(new, marker):
            raise SystemExit(f"invariant section changed: {marker!r}")
    # The sentinel/output-contract tail is the strongest invariant: the
    # entire body from STAGE SIGNAL onward must be byte-identical.
    tail_marker = "STAGE SIGNAL — APPEND TO EVERY ASSISTANT TURN:"
    if prior[prior.index(tail_marker):] != new[new.index(tail_marker):]:
        raise SystemExit("STAGE SIGNAL -> output-contract tail changed")

    # Cross-check against the human-approved draft's fenced literal.
    draft_src = DRAFT.read_text(encoding="utf-8")
    match = re.search(r"```\n(\".*\")\n```", draft_src, flags=re.DOTALL)
    if match is None:
        raise SystemExit("draft fence not found")
    draft_body = _parse_string_literal(match.group(1))
    if draft_body != new:
        diff = "\n".join(
            difflib.unified_diff(
                draft_body.splitlines(), new.splitlines(),
                "approved-draft", "generated", lineterm="", n=1,
            )
        )
        raise SystemExit(f"generated body differs from approved draft:\n{diff}")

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


_MIGRATION_TEMPLATE = '''"""bump coach_system to v6 - battery-v2 vocabulary + ICF session arc

Revision ID: 0159
Revises: 0158
Create Date: 2026-06-10

Closes C-P0-1, C-P0-2, C-P1-1/2/3/4/6 from the coach deep-dive
(docs/14-improvement-report.md). Battery v2 (2026-06-06, migrations
0143-0145) retired Schwartz values and WLCS-16, and the parity sweep
updated every prompt surface EXCEPT this one - the flagship direction
coach has been told to weave personality fields that are never in its
context since 0145 ran. v6 swaps the weaving section to O*NET WIP work
values + IPIP work self-efficacy (with the C1-suppression rule) +
IPIP-NEO-120 facet-divergence guidance, mirroring the 0141/0144
addendum vocabulary.

ICF-competency additions (prompt-engineer drafted, human-approved
2026-06-10 via docs/coach-system-v6-draft.md): session-goal contracting
(Competency 3), commitment close + session-closure ritual (Competency
8), memory-usage directive (open with continuity), permission-based
advice at the base layer, and the self-description fix adding
`negotiation` to both context lists. The addenda-awareness paragraph
also drops v5's "additive, never contradictory" claim - false since
0141/0144 ship addenda that REPLACE the base depth gate.

Byte-identity invariants held vs v5 (enforced by the generator
backend/scripts/_gen_coach_system_v6.py, which derives this file's
_NEW_CONTENT from 0082._NEW_CONTENT by eight exactly-once splices):
the four CORE PRINCIPLE asymmetric-recall blocks, the depth-signal
gate + exemplar (enrichment is deliberately a SEPARATE later
migration so synthesis-rate effects stay attributable), and the
entire STAGE SIGNAL -> output-contract tail.

Known drift deliberately NOT fixed (outside the approved draft's
scope): PRODUCTION CONTEXT still says "5 blocks" while coach.py
assembles six (tone directive landed after 0082). Tracked for the
depth-gate follow-up.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = {prior_sha}
  _NEW_CONTENT   sha256 = {new_sha}

Forward-only in production. Downgrade restores v5 from
prompt_template_versions, same shape as 0082."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0159"
down_revision: str | None = "0158"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_system"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper
# detection if either body diverges between build and apply.
_PRIOR_SHA256 = "{prior_sha}"
_NEW_SHA256 = "{new_sha}"

# v5 body exactly as 0082 installed it (chain guard:
# tests/migrations/test_chain_drift.py asserts this byte-equals
# 0082._NEW_CONTENT).
_PRIOR_CONTENT = {prior_literal}

# v6 body - generated from _PRIOR_CONTENT by
# scripts/_gen_coach_system_v6.py and cross-checked against the
# human-approved draft.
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
    # Delete only the v6 archive row. The v5 archive row written by
    # upgrade() at old_version is intentionally preserved - it is the
    # historical record /admin/prompts version-history revert restores
    # from. Convention matches 0075-0082.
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
