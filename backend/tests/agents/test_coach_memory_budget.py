"""Invariants the compactor's CODE owns, not the model (migration 0193).

Coach memory moved from one rewritten prose blob to discrete entries edited by
add/replace/remove operations. The model proposes; this module disposes. Every
test here pins something the model must not be trusted with:

- ids must resolve to entries we actually loaded for this account;
- PINNED entries are the user's and cannot be replaced or removed;
- one bad operation must not cost the user the whole compaction;
- the per-layer character budget is enforced after projection, before any write;
- over budget after one consolidation retry means KEEP PRIOR, never evict on the
  model's behalf and never loop.

Why the blob went away: a response cut by `max_tokens` lost the `===CONTEXT===`
sentinel, and the v1-compatible split could not tell that from a legitimate
single-part response — so core text was written into the context digest,
mid-sentence, then compounded through every later turn. Operations make that
failure a parse error instead. `tests/…/test_sdk_timeout.py` and the Phase 1
guard cover the residual truncation path.
"""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

from app.agents.coach_memory import (
    _CONTEXT_BUDGET_CHARS,
    _CORE_BUDGET_CHARS,
    _CORE_CONTEXT,
    _over_budget,
    _plan_operations,
    _project_sizes,
)

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_AGENT_SOURCE = (_BACKEND / "app" / "agents" / "coach.py").read_text(encoding="utf-8")


class _Entry:
    """Stand-in for CoachMemoryEntry — only the attributes the pure helpers touch."""

    def __init__(self, text: str, *, context: str = "coach", pinned: bool = False):
        self.id = uuid.uuid4()
        self.text = text
        self.context = context
        self.pinned = pinned


def _by_id(*entries: _Entry) -> dict[str, _Entry]:
    return {str(e.id): e for e in entries}


# ── Operation validation ─────────────────────────────────────────────────────


def test_pinned_entries_survive_replace_and_remove():
    """A pinned entry is the user's. The compactor may work around it, never
    over it — otherwise 'pin this' would mean nothing the moment the model
    decided the entry was stale."""
    pinned = _Entry("Cannot relocate — kids in school", pinned=True)

    plan, rejected = _plan_operations(
        [
            {"op": "replace", "id": str(pinned.id), "text": "Open to relocating"},
            {"op": "remove", "id": str(pinned.id), "reason": "superseded"},
        ],
        _by_id(pinned),
    )

    assert plan == [], "no operation on a pinned entry may reach the plan"
    assert len(rejected) == 2
    assert all("PINNED" in r for r in rejected)


def test_unknown_id_is_rejected_without_aborting_the_batch():
    """Hallucinated ids are expected, not exceptional. Dropping the whole
    compaction over one would cost the user everything else in the batch."""
    real = _Entry("Weighing a pivot into product")

    plan, rejected = _plan_operations(
        [
            {"op": "replace", "id": str(uuid.uuid4()), "text": "invented"},
            {"op": "add", "layer": "context", "text": "Comp is the blocker"},
        ],
        _by_id(real),
    )

    assert len(plan) == 1 and plan[0][0] == "add", "the valid op must still apply"
    assert len(rejected) == 1 and "unknown id" in rejected[0]


def test_malformed_operations_are_skipped_individually():
    good = _Entry("Values autonomy over title")

    plan, rejected = _plan_operations(
        [
            "not an object",
            {"op": "obliterate", "id": str(good.id)},
            {"op": "add", "layer": "soul", "text": "wrong layer"},
            {"op": "add", "layer": "core", "text": "   "},
            {"op": "replace", "id": str(good.id), "text": ""},
            {"op": "add", "layer": "core", "text": "Wants systems work"},
        ],
        _by_id(good),
    )

    assert len(plan) == 1, "only the one well-formed operation should survive"
    assert plan[0] == ("add", "core", "Wants systems work", None)
    assert len(rejected) == 5


def test_add_targets_the_named_layer():
    plan, _ = _plan_operations(
        [
            {"op": "add", "layer": "core", "text": "Senior ops lead, 12 yrs"},
            {"op": "add", "layer": "context", "text": "Deciding whether to stay"},
        ],
        {},
    )
    assert [(p[0], p[1]) for p in plan] == [("add", "core"), ("add", "context")]


# ── Budget projection ────────────────────────────────────────────────────────


def test_projection_accounts_for_add_replace_and_remove():
    """Sizes are projected BEFORE any write, so an over-budget result costs a
    retry rather than a bad row."""
    keep = _Entry("a" * 100)
    drop = _Entry("b" * 50)
    current = {_CORE_CONTEXT: [], "coach": [keep, drop]}

    plan = [
        ("remove", drop, None),
        ("replace", keep, "c" * 10),
        ("add", "context", "d" * 5),
    ]
    sizes = _project_sizes(current, plan, "coach")

    assert sizes["coach"] == 15, "100 - 50 (remove) - 100 + 10 (replace) + 5 (add)"


def test_over_budget_reports_per_layer_overage():
    current = {
        _CORE_CONTEXT: [_Entry("x" * (_CORE_BUDGET_CHARS + 40), context=_CORE_CONTEXT)],
        "coach": [_Entry("y" * 10)],
    }
    over = _over_budget(_project_sizes(current, [], "coach"))

    assert over == {_CORE_CONTEXT: 40}, "only the layer actually over should be reported"


def test_all_pinned_and_over_budget_is_still_detected():
    """The degenerate case: everything is pinned, so no consolidation is
    possible. The compactor must be able to SEE it is over budget in order to
    refuse — the alternative is looping, or silently evicting a pinned entry."""
    pinned = _Entry(
        "z" * (_CONTEXT_BUDGET_CHARS + 100), pinned=True,
    )
    current = {_CORE_CONTEXT: [], "coach": [pinned]}

    plan, rejected = _plan_operations(
        [{"op": "remove", "id": str(pinned.id)}], _by_id(pinned)
    )
    over = _over_budget(_project_sizes(current, plan, "coach"))

    assert plan == [] and rejected, "the pinned entry cannot be removed"
    assert over.get("coach") == 100, "and the overage remains visible, so we can refuse"


# ── Reader wiring ────────────────────────────────────────────────────────────


def _find_function(tree: ast.AST, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} not found")


def test_memory_block_reads_core_row() -> None:
    """Preserved from the retired core-split suite. Without this, core facts are
    written at close but never injected, so coach_system v8's core-facts
    directive references a subsection that never renders (C-P1-9)."""
    fn = _find_function(ast.parse(_COACH_AGENT_SOURCE), "_memory_block")
    assert any(
        isinstance(node, ast.Constant) and node.value == "_core" for node in ast.walk(fn)
    ), "_memory_block no longer reads the '_core' sentinel layer"


def test_memory_block_orders_entries_deterministically() -> None:
    """The memory block ships with `cache_control: ephemeral`. Unordered entry
    rendering would reshuffle it between turns and bust the prompt cache on
    every coach message — a silent, recurring cost regression that no functional
    test would catch."""
    fn = _find_function(ast.parse(_COACH_AGENT_SOURCE), "_memory_block")
    has_order_by = any(
        isinstance(node, ast.Attribute) and node.attr == "order_by" for node in ast.walk(fn)
    )
    assert has_order_by, (
        "_memory_block must ORDER BY a deterministic key (created_at, id) — "
        "without it the cached system block churns every turn"
    )


# ── User edits (plan Step 2, 2026-09-06) ─────────────────────────────────────

from app.agents.coach_memory import edit_fits_budget  # noqa: E402


def test_edit_fits_when_under_budget():
    a = _Entry("x" * 100)
    b = _Entry("y" * 100)
    assert edit_fits_budget([a, b], "coach", replace_id=a.id, new_text="z" * 500)


def test_edit_at_exactly_the_budget_fits():
    a = _Entry("x" * 100, context="coach")
    room = _CONTEXT_BUDGET_CHARS - 100
    assert edit_fits_budget([a], "coach", add_text="z" * room)
    assert not edit_fits_budget([a], "coach", add_text="z" * (room + 1))


def test_edit_over_budget_is_refused_for_both_layers():
    core = [_Entry("c" * (_CORE_BUDGET_CHARS - 10), context=_CORE_CONTEXT)]
    assert edit_fits_budget(core, _CORE_CONTEXT, add_text="tiny")
    assert not edit_fits_budget(core, _CORE_CONTEXT, add_text="x" * 11)
    ctx = [_Entry("c" * (_CONTEXT_BUDGET_CHARS - 10), context="coach")]
    too_long = "c" * (_CONTEXT_BUDGET_CHARS + 1)
    assert not edit_fits_budget(ctx, "coach", replace_id=ctx[0].id, new_text=too_long)


def test_replace_counts_the_delta_not_the_sum():
    a = _Entry("x" * (_CONTEXT_BUDGET_CHARS - 5))
    # Shortening an entry that fills the layer must fit.
    assert edit_fits_budget([a], "coach", replace_id=a.id, new_text="short")
    # Growing it by 6 chars tips over.
    grown = "x" * (_CONTEXT_BUDGET_CHARS + 1)
    assert not edit_fits_budget([a], "coach", replace_id=a.id, new_text=grown)


def test_unknown_replace_id_is_treated_as_no_change():
    a = _Entry("x" * 10)
    assert edit_fits_budget([a], "coach", replace_id=uuid.uuid4(), new_text="y" * 20)


def test_pinned_semantics_unchanged_by_the_ux_layer():
    """`_plan_operations` still refuses replace/remove on pinned rows — the
    compactor can never overwrite what the user wrote."""
    pinned = _Entry("user wrote this", pinned=True)
    plan, rejected = _plan_operations(
        [
            {"op": "remove", "id": str(pinned.id)},
            {"op": "replace", "id": str(pinned.id), "text": "x"},
        ],
        _by_id(pinned),
    )
    assert plan == []
    assert len(rejected) == 2
