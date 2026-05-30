"""Unit tests for the bullet truncation helper in role_summary_restructurer.

Regression for two bugs:
1. Mid-word truncation — bullets were hard-sliced `s[:120]`, cutting a slightly
   over-limit bullet mid-word ("...across North America with mark").
2. CV-length over-strictness — the 160-char display guard chopped a complete
   ~175-char Career Base bullet to "...and executive...". The ceiling is now 280
   (a runaway guard only); normal one-to-two-line bullets pass through whole.

`_truncate_bullet` caps at _MAX_BULLET_CHARS on a word boundary with an ellipsis,
and drops a dangling connector ("and"/"with"/…) so a rare genuine cut never reads
like a bug.

Pure function — no LLM, no network, no DB.
"""

from __future__ import annotations

from app.agents.role_summary_restructurer import _MAX_BULLET_CHARS, _truncate_bullet


def test_short_bullet_is_unchanged():
    s = "Led the migration of 40 services to microservices, cutting p95 latency 60%."
    assert _truncate_bullet(s) == s


def test_realworld_overshoot_is_kept_whole():
    # The LLM targets <=120 but lands ~130; that must render in full, not be cut.
    s = (
        "Led customer and partner engagements driving business development for "
        "Managed Services IT across North America with market scoping"
    )
    assert 120 < len(s) <= _MAX_BULLET_CHARS
    assert _truncate_bullet(s) == s


def test_overlong_bullet_is_cut_on_word_boundary_with_ellipsis():
    s = "alpha " * 60  # 360 chars, far over the ceiling
    out = _truncate_bullet(s)
    assert out.endswith("…")
    assert len(out) <= _MAX_BULLET_CHARS
    # Never mid-word: every whitespace-separated token before the ellipsis is the
    # intact word "alpha".
    body = out[:-1].strip()
    assert all(tok == "alpha" for tok in body.split())


def test_truncated_cut_drops_dangling_connector():
    # Construct a runaway bullet whose word-boundary cut lands right after a
    # connector ("... and <longword>"); the strip must remove the dangling "and".
    s = ("alpha " * 45) + "and " + ("z" * 30)
    assert len(s) > _MAX_BULLET_CHARS
    out = _truncate_bullet(s)
    assert out.endswith("…")
    assert len(out) <= _MAX_BULLET_CHARS
    body = out[:-1].rstrip()
    assert not body.endswith("and")
    assert body.split()[-1] == "alpha"


def test_no_internal_space_falls_back_to_hard_cut():
    # Pathological single long token: still capped, still ends with the ellipsis.
    s = "x" * 300
    out = _truncate_bullet(s)
    assert out.endswith("…")
    assert len(out) <= _MAX_BULLET_CHARS


def test_boundary_exactly_at_ceiling_is_unchanged():
    s = "a" * _MAX_BULLET_CHARS
    assert _truncate_bullet(s) == s
