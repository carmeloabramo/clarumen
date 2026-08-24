"""Unit tests for the tailoring per-call steering machinery (2026-06-07
verified-length + role-cutoff ship): directive templates, the overage
percentage steer, the assessment digest, and _append_steering assembly."""
from __future__ import annotations

from app.agents.tailoring import (
    _CHROME_LINES_TWO_PAGE,
    _CONDENSE_DIRECTIVE,
    _INSTRUCTIONS_FRAMING,
    _LINES_PER_PAGE,
    _ROLE_CUTOFF_DIRECTIVE,
    _ROLE_CUTOFF_DROP,
    _ROLE_CUTOFF_FOLD,
    _STEER_MARGIN_LINES,
    _append_steering,
    _assessment_digest,
    _length_budget_block,
    _overage_pct,
    _overage_steer,
    _role_placement_block,
)

# ---------------------------------------------------------------- templates

def test_condense_directive_renders_with_steer() -> None:
    """{pages} AND {steer} must both render — a template/caller placeholder
    mismatch raises KeyError at request time, which is exactly the class of
    breakage this pins."""
    text = _CONDENSE_DIRECTIVE.format(pages=3, steer=_overage_steer(3, 0.2))
    assert "3 pages" in text
    assert "Cut AT LEAST" in text


def test_condense_directive_has_tail_squeeze_order() -> None:
    """Small-overflow cut order (low-relevance Certifications -> mid-tier
    bullets) is the fix for the Adyen 3rd-page-20%-full case; its loss reverts
    condense to bullet-trimming only. Interests are now KEPT (a default-on
    culture-fit touch) and cut only as a last resort — its loss would revert
    interests to first-cut."""
    assert "Interests" in _CONDENSE_DIRECTIVE
    assert "Certifications" in _CONDENSE_DIRECTIVE
    assert "LAST" in _CONDENSE_DIRECTIVE  # interests cut only as a last resort


def test_condense_directive_protects_role_summaries() -> None:
    """The condense pass must KEEP per-role context summaries on primary and
    mid-tier roles — they are not a length lever (tailoring v17 / migration
    0157). Losing this clause reverts to the silent-on-summaries condense that
    dropped summaries on relevant roles under page pressure."""
    assert "not a length lever" in _CONDENSE_DIRECTIVE
    assert "summary" in _CONDENSE_DIRECTIVE


def test_role_cutoff_directive_renders_both_treatments() -> None:
    fold = _ROLE_CUTOFF_DIRECTIVE.format(years=12, treatment=_ROLE_CUTOFF_FOLD)
    drop = _ROLE_CUTOFF_DIRECTIVE.format(years=10, treatment=_ROLE_CUTOFF_DROP)
    assert "12 years" in fold and "Other experiences" in fold
    assert "OMIT" in drop and "never" in drop.lower()


def test_instructions_framing_locks_fabrication() -> None:
    text = _INSTRUCTIONS_FRAMING.format(preferences="x")
    assert "NEVER override" in text
    assert "anti-fabrication" in text


# ------------------------------------------------------------- overage pct

def test_overage_pct_values() -> None:
    """3 pages -> ~33% cut, 4 -> 50%, 5 -> 60%; <=2 pages floors at 10
    (defensive — the endpoint only condenses when over)."""
    assert _overage_pct(3) == 33
    assert _overage_pct(4) == 50
    assert _overage_pct(5) == 60
    assert _overage_pct(2) == 10
    assert _overage_pct(1) == 10


def test_overage_steer_line_level_with_fill() -> None:
    """3 pages with a 20%-full last page is ~9 rendered lines over (0.2 x 45);
    the steer must say so and demand at least lines+margin."""
    steer = _overage_steer(3, 0.2)
    assert "9 line(s)" in steer
    assert "20% full" in steer
    assert f"AT LEAST {9 + _STEER_MARGIN_LINES} lines" in steer


def test_overage_steer_counts_full_intermediate_pages() -> None:
    """4 pages at 50% fill = 1.5 pages of overflow ~= 68 lines."""
    steer = _overage_steer(4, 0.5)
    assert "68 line(s)" in steer


def test_overage_steer_falls_back_to_pct_without_fill() -> None:
    """No fill measurement (WeasyPrint internals drifted) -> pct language,
    never a crash."""
    steer = _overage_steer(3, None)
    assert "33%" in steer
    assert "line(s)" not in steer


def test_overage_steer_names_final_page_content() -> None:
    """The v3 steer quotes what physically sits on the overflow page and
    demands whole-line deletions — six 3->3 passes (2026-06-07) showed that
    'how much' without 'where' gets token cuts that remove no rendered
    lines."""
    steer = _overage_steer(3, 0.1, "Certifications Lean Six Sigma PRINCE2")
    assert "Certifications Lean Six Sigma PRINCE2" in steer
    assert "DELETING whole entries" in steer


def test_overage_steer_escalates_on_retry() -> None:
    steer = _overage_steer(3, 0.1, "Certifications", attempt=2)
    assert "DOUBLE" in steer
    assert steer.startswith("A previous condense pass failed")
    # attempt 1 must NOT carry the escalation
    assert "DOUBLE" not in _overage_steer(3, 0.1, "Certifications", attempt=1)


def test_overage_steer_caps_excerpt() -> None:
    steer = _overage_steer(3, 0.1, "x" * 1000)
    assert "x" * 301 not in steer


# -------------------------------------------------------- assessment digest

def test_digest_renders_matches_and_gaps() -> None:
    d = _assessment_digest({
        "matches": [{"requirement": "Python", "strength": "strong"}],
        "gaps": [{"requirement": "Kubernetes", "severity": "soft"}],
    })
    assert d is not None
    assert "[STRONG] Python" in d
    assert "[SOFT] Kubernetes" in d
    # Anti-fabrication framing rides along with the gaps section.
    assert "do not fabricate" in d


def test_digest_none_on_missing_or_malformed() -> None:
    """Malformed payloads must yield None (skip the digest), never a
    headers-only block and never an exception that blocks the tailor call —
    same defensive posture as match_score.compute_match_score."""
    assert _assessment_digest(None) is None
    assert _assessment_digest({}) is None
    assert _assessment_digest({"matches": "garbage"}) is None
    assert _assessment_digest({"matches": [{"strength": "strong"}]}) is None  # no requirement
    assert _assessment_digest([1, 2]) is None  # type: ignore[arg-type]


def test_digest_gaps_only() -> None:
    d = _assessment_digest({"gaps": [{"requirement": "X", "severity": "blocker"}]})
    assert d is not None and d.startswith("Gaps")


# --------------------------------------------------------- steering assembly

def test_append_steering_noop_by_default() -> None:
    system: list[dict] = []
    _append_steering(system, None, "fold", None)
    assert system == []


def test_append_steering_cutoff_picks_treatment() -> None:
    fold_sys: list[dict] = []
    _append_steering(fold_sys, 12, "fold", None)
    drop_sys: list[dict] = []
    _append_steering(drop_sys, 12, "drop", None)
    assert len(fold_sys) == 1 and "Other experiences" in fold_sys[0]["text"]
    assert len(drop_sys) == 1 and "OMIT" in drop_sys[0]["text"]


def test_append_steering_wraps_instructions_as_user_data() -> None:
    """The free-text preferences must land inside <user_data> so the DATA
    HANDLING anchor literally classifies them — unwrapped splice would give
    pasted text instruction-level authority."""
    system: list[dict] = []
    _append_steering(system, None, "fold", "emphasise fintech")
    assert len(system) == 1
    assert "<user_data" in system[0]["text"]
    assert "emphasise fintech" in system[0]["text"]


def test_append_steering_skips_blank_instructions() -> None:
    system: list[dict] = []
    _append_steering(system, None, "fold", "   ")
    assert system == []


# ------------------------------------------------------- role placements

class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self._rows

    def all(self):
        return self._rows


class _FakeDB:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, _q):
        return _FakeResult(self._rows)


def _roles():
    from datetime import date
    from types import SimpleNamespace
    return [
        SimpleNamespace(id="r1", company="Acme", title="Lead",
                        start_date=date(2015, 1, 1), end_date=date(2018, 1, 1)),
        SimpleNamespace(id="r2", company="Beta", title="PM",
                        start_date=date(2020, 1, 1), end_date=None),
    ]


def test_role_placement_block_groups_and_names() -> None:
    from uuid import uuid4
    block = _role_placement_block(
        _FakeDB(_roles()), uuid4(), {"r1": "other", "r2": "main"}
    )
    assert block is not None
    assert "Acme — Lead (2015–2018)" in block
    assert "Beta — PM (2020–now)" in block
    assert "override" in block  # explicit placements beat the tiering
    assert "never fabricate continuity" in block


def test_role_placement_block_ignores_unknown_ids_and_states() -> None:
    """A deleted career role or a bogus state must never break tailoring —
    silently dropped; nothing valid left -> no block at all."""
    from uuid import uuid4
    assert _role_placement_block(
        _FakeDB(_roles()), uuid4(), {"gone": "exclude", "r1": "bogus"}
    ) is None
    assert _role_placement_block(_FakeDB(_roles()), uuid4(), None) is None
    assert _role_placement_block(_FakeDB(_roles()), uuid4(), {}) is None


def test_append_steering_places_placement_block() -> None:
    system: list[dict] = []
    _append_steering(system, None, "fold", None, placement_block="# ROLE PLACEMENT\nx")
    assert len(system) == 1 and system[0]["text"].startswith("# ROLE PLACEMENT")


# ---------------------------------------------------------- length budget
#
# Every span below is FROZEN (explicit start AND end dates) rather than
# open-ended. A role with end_date=None grows a year every year, so a fixture
# sitting near the 10-year page boundary would silently flip branch one day and
# fail a test nobody touched — the same time-anchored trap as the backup-monitor
# test fixed on 2026-08-23.

def _frozen_roles(*spans):
    from datetime import date
    from types import SimpleNamespace
    return [
        SimpleNamespace(
            start_date=date(a, 1, 1),
            end_date=None if b is None else date(b, 1, 1),
        )
        for a, b in spans
    ]


def test_length_budget_none_without_roles() -> None:
    """No career roles -> the <10y / >=10y branch is unknowable. Returning None
    leaves the prompt's own prose ceiling in charge rather than asserting a
    page count that may be wrong."""
    from uuid import uuid4
    assert _length_budget_block(_FakeDB([]), uuid4()) is None


def test_length_budget_two_pages_for_long_career() -> None:
    """18 frozen years -> the 2-page branch, and the arithmetic the model is
    handed must be internally consistent: 2 * _LINES_PER_PAGE, minus the
    margin, minus chrome."""
    from uuid import uuid4
    block = _length_budget_block(_FakeDB(_frozen_roles((2000, 2018))), uuid4())
    assert block is not None
    total = 2 * _LINES_PER_PAGE
    target = total - _STEER_MARGIN_LINES
    assert "within 2 page(s)" in block
    assert f"about {total} rendered lines" in block
    assert f"AT MOST {target}" in block
    assert f"roughly {target - _CHROME_LINES_TWO_PAGE} rendered lines" in block
    assert "`Other experiences` paragraph" in block


def test_length_budget_one_page_for_short_career() -> None:
    """4 frozen years -> the 1-page branch, and no Other-experiences tail to
    pay for (a <10y CV has no folded role cluster)."""
    from uuid import uuid4
    block = _length_budget_block(_FakeDB(_frozen_roles((2018, 2022))), uuid4())
    assert block is not None
    assert "within 1 page(s)" in block
    assert f"about {_LINES_PER_PAGE} rendered lines" in block
    assert "`Other experiences` paragraph" not in block


def test_length_budget_counts_only_roles_inside_the_cutoff() -> None:
    """The body budget is divided across roles carrying FULL bullets, so the
    count must respect the detail cutoff — roles older than it fold into one
    paragraph and do not each claim bullet lines."""
    from uuid import uuid4
    roles = _frozen_roles((2000, 2005), (2005, 2018), (2018, None))
    block = _length_budget_block(_FakeDB(roles), uuid4(), role_cutoff_years=12)
    assert block is not None
    # 2000-2005 ended well outside a 12-year window; the other two did not.
    assert "across the 2 role(s)" in block


def test_length_budget_tolerates_a_current_role() -> None:
    """end_date=None means 'still there' — it must resolve to today, not crash
    on a None subtraction."""
    from uuid import uuid4
    block = _length_budget_block(_FakeDB(_frozen_roles((2005, None))), uuid4())
    assert block is not None
    assert "within 2 page(s)" in block


def test_length_budget_forbids_trimming_afterwards() -> None:
    """The behavioural core of the block. Telemetry (2026-08-24): the first
    pass overshot 70/70 times, and only 13.5% of condense passes recovered the
    page. Cutting after the fact does not work, so the instruction to cut
    DURING drafting is the load-bearing sentence — not the numbers."""
    from uuid import uuid4
    block = _length_budget_block(_FakeDB(_frozen_roles((2000, 2018))), uuid4())
    assert block is not None
    assert "Do NOT write long" in block
    assert "RENDERED lines, not markdown lines" in block

