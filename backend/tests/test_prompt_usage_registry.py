"""Static shape guard for the prompt-usage registry (runs in default CI).

Pure-Python: imports only app.services.prompt_usage (no agent/anthropic
import), so it runs in the SQLite unit job. The completeness check against
the actually-seeded kinds lives in tests/integration/test_prompt_usage_pg.py
(needs a migrated Postgres).
"""
from __future__ import annotations

from app.services.prompt_usage import PROMPT_USAGE, PromptUsageMeta


def test_registry_is_populated() -> None:
    assert len(PROMPT_USAGE) >= 25, "registry looks truncated"


def test_every_entry_is_well_formed() -> None:
    for kind, meta in PROMPT_USAGE.items():
        assert isinstance(meta, PromptUsageMeta), kind
        for field in ("agent", "route", "backend", "trigger", "frontend", "description"):
            value = getattr(meta, field)
            assert isinstance(value, str) and value, f"{kind}.{field} is empty"
        assert isinstance(meta.user_facing, bool), kind


def test_coach_family_shares_one_agent() -> None:
    """The coach system + addenda + synthesis all log under agent='coach',
    which is why per-kind stats fall back to the shared agent total."""
    coach_agent_kinds = {k for k, m in PROMPT_USAGE.items() if m.agent == "coach"}
    assert {"coach_system", "coach_synthesis"} <= coach_agent_kinds
    # The non-coach agents back exactly one kind each (apart from enrich's
    # interview_mock pair) — sanity that 'coach' is the multiplexed one.
    assert len(coach_agent_kinds) >= 5
