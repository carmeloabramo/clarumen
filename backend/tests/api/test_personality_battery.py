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


def test_deep_profile_bank_matches_official_structure() -> None:
    """IPIP-NEO-120: exactly 120 items, 4 per facet, 30 facets, 6 facets
    per domain — the structure of Johnson's official item key. A drifted
    count means someone edited the bank away from the published instrument.

    Since the 2026-08 i18n refactor the item TEXT lives in the locale JSON
    (count validated by frontend/scripts/validate-personality-i18n.mjs); the
    index-locked scoring metadata — a [facet key, reverse-keyed] tuple per
    item — lives in BIG5_DEEP_META on the page. This guards that metadata's
    shape (the frontend validator only checks the text array's length)."""
    import re
    from collections import Counter

    # Slice from the BIG5_DEEP_META definition; the [".", bool] tuple form
    # only occurs inside that array (BIG5_FACETS is a bare string list), so the
    # regex below matches exactly the 120 scoring entries.
    block = _FRONTEND_TESTS_PAGE.split("BIG5_DEEP_META")[1]
    keys = re.findall(r'\[\s*"([OCEAN][1-6])",\s*(?:true|false)\s*\]', block)
    assert len(keys) == 120, f"deep bank has {len(keys)} facet keys, expected 120"
    per_facet = Counter(keys)
    assert len(per_facet) == 30 and all(v == 4 for v in per_facet.values()), per_facet
    per_domain = Counter(k[0] for k in per_facet)
    assert per_domain == {"O": 6, "C": 6, "E": 6, "A": 6, "N": 6}, per_domain


def test_strategy_context_renders_working_style_facets() -> None:
    """The deep profile's coach payoff is the facet line + reading guide
    in _strategy_context, gated on facet-key presence (C1, the canonical
    first facet, which also carries the self-efficacy signal)."""
    src = (_BACKEND / "app" / "agents" / "__init__.py").read_text(encoding="utf-8")
    assert "Working-style facets (IPIP-NEO-120)" in src
    assert '"C1" in s' in src, "facet block lost its presence gate"
    assert '("C1", "Self-Efficacy")' in src, "C1 left the facet line"
    assert "Facet reading guide" in src


def test_work_agency_suppressed_when_deep_facets_exist() -> None:
    """2026-06-06 postmortem blocker: work_agency IS the IPIP analog of
    the deep profile's C1 facet (4 shared verbatim items). When deep
    facets exist, the standalone work_agency line must be suppressed or
    the coach receives two overlapping signals from the same items."""
    src = (_BACKEND / "app" / "agents" / "__init__.py").read_text(encoding="utf-8")
    assert '"work_agency" in by_kind and "C1" not in by_kind.get("big5", {})' in src, (
        "_strategy_context lost the work_agency/C1 dedup gate — the coach "
        "would get the same self-efficacy construct twice, looking like "
        "two independent signals."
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
