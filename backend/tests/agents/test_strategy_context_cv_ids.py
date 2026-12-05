"""Master CVs reach the model by title, with the slot key marked internal.

The coach once told a user "you've built one out (the slot_3 variant)":
the context headed each draft `### Variant: slot_3 — <title>`, so the model
treated the slot key as the CV's name. Agents with structured output
(assessor's recommended_cv_slot, provenance sources) still need the key,
so it stays, but as a bracketed id after the title with a rule against
using it in prose.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.agents import _strategy_context
from tests.agents.test_strategy_context_personality import ACCOUNT_ID, _FakeSession


def _context() -> str:
    cvs = [
        SimpleNamespace(variant="slot_3", title="Senior Strategy & Operations", content_md="# CV"),
    ]
    return _strategy_context(_FakeSession([]), ACCOUNT_ID, master_cvs=cvs)


def test_master_cv_headed_by_title_with_internal_id() -> None:
    out = _context()
    assert "### Master CV: Senior Strategy & Operations [id: slot_3]" in out
    assert "Variant: slot_3" not in out


def test_context_forbids_slot_ids_in_prose() -> None:
    out = _context()
    assert "Never write that id in prose to the candidate" in out
