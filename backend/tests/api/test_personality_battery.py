"""Guards on the personality battery v2 (2026-06-06, simplified same-day
for the single-user product: legacy schwartz/wlcs handling removed
entirely — items, stored rows (migration 0145), API branches, and render
fallbacks).

The compliance contract that must never regress: the retired licensed
instruments (Schwartz PVQ-21, CC BY-NC-ND; Spector WLCS, commercial fee)
can never be administered again, and their item text never re-enters the
repo.
"""
from __future__ import annotations

from pathlib import Path

from app.api.personality import ACTIVE_TESTS

_BACKEND = Path(__file__).resolve().parents[2]
_FRONTEND_TESTS_PAGE = (
    _BACKEND.parent / "frontend" / "src" / "pages" / "PersonalityTests.tsx"
).read_text(encoding="utf-8")


def test_active_battery_is_exactly_v2() -> None:
    assert ACTIVE_TESTS == {"big5", "riasec", "wip", "work_agency"}, (
        "the administrable battery drifted — schwartz/wlcs must never "
        "return (licensing), and new kinds need their own review."
    )


def test_licensed_item_banks_left_the_repo() -> None:
    """The compliance fix is the ITEMS leaving the codebase. Sentinel
    phrases from the removed verbatim banks must not reappear in the
    test page (PVQ-21 portrait / WLCS item)."""
    for sentinel in (
        "It's important to him to be rich",  # PVQ-21 portrait (pow)
        "Getting the job you want is mostly a matter of luck",  # WLCS item
    ):
        assert sentinel not in _FRONTEND_TESTS_PAGE, (
            f"licensed item text re-entered PersonalityTests.tsx: {sentinel!r}"
        )


def test_strategy_context_has_no_legacy_branches() -> None:
    """Migration 0145 dropped the stored rows; dead render branches for
    schwartz/wlcs in _strategy_context would be unreachable code that
    invites confusion about whether the kinds still exist."""
    src = (_BACKEND / "app" / "agents" / "__init__.py").read_text(encoding="utf-8")
    for legacy in ('"schwartz" in by_kind', '"wlcs" in by_kind'):
        assert legacy not in src, (
            f"_strategy_context regained a legacy render branch: {legacy}"
        )
