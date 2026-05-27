"""Unit tests for the match-score derivation (Bucket B B24).

Pure-function tests — no DB, no Anthropic. The formula is deterministic
so the test surface is the cartesian product of meaningful inputs +
edge cases (malformed payloads, out-of-range fields, empty arrays).
"""
from __future__ import annotations

from app.services.match_score import compute_match_score

# ── Happy-path anchor cases ────────────────────────────────────────────


def test_min_fit_no_modifiers() -> None:
    """fit_score=1, no energy mod, no gaps → 10."""
    payload = {"overall": {"fit_score": 1}, "energy_alignment": "medium", "gaps": []}
    assert compute_match_score(payload) == 10


def test_max_fit_no_modifiers() -> None:
    """fit_score=10, no energy mod, no gaps → 100."""
    payload = {"overall": {"fit_score": 10}, "energy_alignment": "medium", "gaps": []}
    assert compute_match_score(payload) == 100


def test_high_energy_bonus() -> None:
    """fit_score=7 + high energy → 75."""
    payload = {"overall": {"fit_score": 7}, "energy_alignment": "high", "gaps": []}
    assert compute_match_score(payload) == 75


def test_low_energy_penalty() -> None:
    """fit_score=7 + low energy → 65."""
    payload = {"overall": {"fit_score": 7}, "energy_alignment": "low", "gaps": []}
    assert compute_match_score(payload) == 65


# ── Gap penalties ──────────────────────────────────────────────────────


def test_blocker_gap_penalty() -> None:
    """fit_score=8, one blocker gap → 70 (80 - 10)."""
    payload = {
        "overall": {"fit_score": 8},
        "energy_alignment": "medium",
        "gaps": [
            {
                "requirement": "x",
                "severity": "blocker",
                "what_is_missing": "y",
                "mitigation": "z",
            }
        ],
    }
    assert compute_match_score(payload) == 70


def test_soft_gap_penalty() -> None:
    """fit_score=8, three soft gaps → 71 (80 - 9)."""
    payload = {
        "overall": {"fit_score": 8},
        "energy_alignment": "medium",
        "gaps": [{"severity": "soft"}, {"severity": "soft"}, {"severity": "soft"}],
    }
    assert compute_match_score(payload) == 71


def test_nice_to_have_gap_no_penalty() -> None:
    """nice_to_have gaps never subtract (by design)."""
    payload = {
        "overall": {"fit_score": 6},
        "energy_alignment": "medium",
        "gaps": [{"severity": "nice_to_have"}] * 5,
    }
    assert compute_match_score(payload) == 60


def test_mixed_gaps_compose() -> None:
    """Mixed gap severities sum independently."""
    payload = {
        "overall": {"fit_score": 9},
        "energy_alignment": "high",
        "gaps": [
            {"severity": "blocker"},      # -10
            {"severity": "soft"},          # -3
            {"severity": "soft"},          # -3
            {"severity": "nice_to_have"},  # 0
        ],
    }
    # 9 * 10 + 5 - 10 - 3 - 3 = 79
    assert compute_match_score(payload) == 79


# ── Clamping ───────────────────────────────────────────────────────────


def test_clamps_above_100() -> None:
    """fit_score=10 + high energy → would be 105; clamps to 100."""
    payload = {"overall": {"fit_score": 10}, "energy_alignment": "high", "gaps": []}
    assert compute_match_score(payload) == 100


def test_additive_then_clamp_semantics() -> None:
    """Modifiers compose ADDITIVELY before the clamp — a blocker pulling the
    overflow back into range yields the additive result, not 100.

    fit_score=10 + high energy + 1 blocker = 100 + 5 - 10 = 95.
    Documents the formula's "additive then clamp" semantics explicitly so
    a future refactor that clamps each term independently fails the test.
    """
    payload = {
        "overall": {"fit_score": 10},
        "energy_alignment": "high",
        "gaps": [{"severity": "blocker"}],
    }
    assert compute_match_score(payload) == 95


def test_clamps_below_zero() -> None:
    """fit_score=1 + low energy + 5 blockers → would be -50; clamps to 0."""
    payload = {
        "overall": {"fit_score": 1},
        "energy_alignment": "low",
        "gaps": [{"severity": "blocker"}] * 5,
    }
    assert compute_match_score(payload) == 0


# ── None / malformed input ─────────────────────────────────────────────


def test_none_payload() -> None:
    assert compute_match_score(None) is None


def test_not_a_dict() -> None:
    assert compute_match_score("not a dict") is None  # type: ignore[arg-type]
    assert compute_match_score([1, 2, 3]) is None  # type: ignore[arg-type]


def test_missing_overall() -> None:
    assert compute_match_score({"energy_alignment": "high"}) is None


def test_overall_not_a_dict() -> None:
    assert compute_match_score({"overall": "broken"}) is None


def test_missing_fit_score() -> None:
    assert compute_match_score({"overall": {"tier": "A"}}) is None


def test_fit_score_out_of_range_below() -> None:
    assert compute_match_score({"overall": {"fit_score": 0}}) is None


def test_fit_score_out_of_range_above() -> None:
    assert compute_match_score({"overall": {"fit_score": 11}}) is None


def test_fit_score_wrong_type() -> None:
    assert compute_match_score({"overall": {"fit_score": "7"}}) is None
    assert compute_match_score({"overall": {"fit_score": 7.5}}) is None


def test_gaps_not_a_list() -> None:
    """Malformed gaps payload is tolerated — base fit_score still wins."""
    payload = {"overall": {"fit_score": 6}, "gaps": "should-be-a-list"}
    assert compute_match_score(payload) == 60


def test_gap_entry_not_a_dict() -> None:
    """Non-dict gap entries are skipped, not crashed on."""
    payload = {
        "overall": {"fit_score": 6},
        "gaps": ["not a dict", {"severity": "blocker"}, None],
    }
    # Only the one valid blocker fires.
    assert compute_match_score(payload) == 50


def test_unknown_severity_skipped() -> None:
    """Severity values outside the documented enum don't penalise."""
    payload = {
        "overall": {"fit_score": 5},
        "gaps": [{"severity": "weird-future-value"}],
    }
    assert compute_match_score(payload) == 50


# ── Real-shape sanity check ────────────────────────────────────────────


def test_full_assessment_payload_shape() -> None:
    """Smoke-test against a payload that matches the actual Assessment
    schema from app.schemas.assessment — strength/severity/etc fields
    populated as they would be in production. The formula reads only the
    fields it cares about; extra fields are ignored, not crashed on.
    """
    payload = {
        "overall": {
            "fit_score": 8,
            "tier": "A",
            "recommended_cv_slot": "slot_1",
            "apply_recommendation": "apply",
            "rationale": "Strong technical match...",
        },
        "matches": [
            {"requirement": "Python expertise", "strength": "strong", "evidence": []},
        ],
        "gaps": [
            {
                "requirement": "Kubernetes production experience",
                "severity": "soft",
                "what_is_missing": "Direct K8s ownership",
                "mitigation": "Adjacent docker-compose experience",
            },
        ],
        "hidden_signals": ["startup pace"],
        "energy_alignment": "high",
    }
    # 8 * 10 + 5 (high) - 3 (one soft gap) = 82
    assert compute_match_score(payload) == 82
