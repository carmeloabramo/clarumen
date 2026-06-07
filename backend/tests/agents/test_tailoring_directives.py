"""Unit tests for the tailoring per-call steering machinery (2026-06-07
verified-length + role-cutoff ship): directive templates, the overage
percentage steer, the assessment digest, and _append_steering assembly."""
from __future__ import annotations

from app.agents.tailoring import (
    _CONDENSE_DIRECTIVE,
    _INSTRUCTIONS_FRAMING,
    _ROLE_CUTOFF_DIRECTIVE,
    _ROLE_CUTOFF_DROP,
    _ROLE_CUTOFF_FOLD,
    _append_steering,
    _assessment_digest,
    _overage_pct,
)


# ---------------------------------------------------------------- templates

def test_condense_directive_renders_with_numeric_steer() -> None:
    """{pages} AND {pct} must both render — a template/caller placeholder
    mismatch raises KeyError at request time, which is exactly the class of
    breakage this pins."""
    text = _CONDENSE_DIRECTIVE.format(pages=3, pct=33)
    assert "3 pages" in text
    assert "33%" in text


def test_role_cutoff_directive_renders_both_treatments() -> None:
    fold = _ROLE_CUTOFF_DIRECTIVE.format(years=12, treatment=_ROLE_CUTOFF_FOLD)
    drop = _ROLE_CUTOFF_DIRECTIVE.format(years=10, treatment=_ROLE_CUTOFF_DROP)
    assert "12 years" in fold and "Earlier Experience" in fold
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
    assert len(fold_sys) == 1 and "Earlier Experience" in fold_sys[0]["text"]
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
