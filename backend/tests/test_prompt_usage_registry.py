"""Static shape guard for the prompt-usage registry (runs in default CI).

Pure-Python: imports only app.services.prompt_usage (no agent/anthropic
import), so it runs in the SQLite unit job. The completeness check against
the actually-seeded kinds lives in tests/integration/test_prompt_usage_pg.py
(needs a migrated Postgres).
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.services.prompt_usage import PROMPT_USAGE, PromptUsageMeta

_BACKEND_APP = Path(__file__).resolve().parent.parent / "app"

# Agents that bypass call() (no llm_usage row is ever written) — their registry
# `agent` is a label, not a live-stats key, so it legitimately won't appear as a
# call() literal. See CLAUDE.md "Backend agent calls".
_BYPASS_AGENTS = {
    "safety_distress",
    "topic_classifier",
    "role_summary_restructurer",
    "coach_extractor",
}


def _call_agent_literals() -> set[str]:
    """Every string literal passed as the first positional arg to call() /
    call_stream() across app/agents + app/services — i.e. the exact values that
    land in llm_usage.agent. The registry's stats keys must come from this set."""
    out: set[str] = set()
    for sub in ("agents", "services"):
        for path in (_BACKEND_APP / sub).glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                fn = node.func
                name = (
                    fn.id if isinstance(fn, ast.Name)
                    else fn.attr if isinstance(fn, ast.Attribute)
                    else None
                )
                if name not in ("call", "call_stream", "call_json"):
                    continue
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    out.add(first.value)
    return out


def test_registry_is_populated() -> None:
    assert len(PROMPT_USAGE) >= 25, "registry looks truncated"


def test_every_entry_is_well_formed() -> None:
    for kind, meta in PROMPT_USAGE.items():
        assert isinstance(meta, PromptUsageMeta), kind
        for field in ("agent", "route", "backend", "trigger", "frontend", "description"):
            value = getattr(meta, field)
            assert isinstance(value, str) and value, f"{kind}.{field} is empty"
        assert isinstance(meta.user_facing, bool), kind


def test_registry_agents_match_real_call_literals() -> None:
    """A registry `agent` that isn't a real call() first-arg (and isn't a known
    call()-bypass agent) silently produces permanently-zero stats in the panel."""
    known = _call_agent_literals()
    bad = {
        kind: meta.agent
        for kind, meta in PROMPT_USAGE.items()
        if meta.agent not in known and meta.agent not in _BYPASS_AGENTS
    }
    assert not bad, (
        "registry `agent` values that match no call()/call_stream() first-arg "
        f"(stats would be permanently 0): {bad}"
    )


def test_coach_family_shares_one_agent() -> None:
    """The coach system + addenda + synthesis all log under agent='coach',
    which is why per-kind stats fall back to the shared agent total."""
    coach_agent_kinds = {k for k, m in PROMPT_USAGE.items() if m.agent == "coach"}
    assert {"coach_system", "coach_synthesis"} <= coach_agent_kinds
    # The non-coach agents back exactly one kind each (apart from enrich's
    # interview_mock pair) — sanity that 'coach' is the multiplexed one.
    assert len(coach_agent_kinds) >= 5
