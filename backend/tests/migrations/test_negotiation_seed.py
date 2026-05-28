"""Static guard on migration 0104 (B22 negotiation seed).

Pins the two invariants the migration exists to establish:

1. The widened CHECK constraint string includes 'negotiation' — else
   inserting a negotiation session raises a constraint violation.
2. Both prompt kinds are seeded — else `get_prompt` raises at
   prompt-assembly time for the negotiation addendum / synthesis.

Text-level (not import-level) so it collects without the Anthropic SDK
or a DB, matching the AST-only convention used across the wiring tests.
"""
from __future__ import annotations

from pathlib import Path

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "0104_coach_negotiation_seed.py"
)
_SRC = _MIGRATION.read_text(encoding="utf-8")


def test_check_constraint_includes_negotiation() -> None:
    assert "'negotiation'" in _SRC, (
        "migration 0104 no longer references 'negotiation' — the "
        "coach_sessions.context CHECK constraint must accept it."
    )
    # The new constraint must list all five contexts; the old one (used
    # by downgrade) must not include negotiation.
    assert (
        "'coach', 'career_base', 'offer_decision', 'promotion', 'negotiation'"
        in _SRC
    ), "migration 0104 widened CHECK constraint must enumerate all five contexts."


def test_seeds_both_prompt_kinds() -> None:
    for kind in ("coach_negotiation_addendum", "coach_negotiation_synthesis"):
        assert kind in _SRC, f"migration 0104 must seed the `{kind}` prompt template."
