"""`agents.render_offer_sections`: the offers part of `_strategy_context`,
shared with Model lab. 2+ offers give the decision section with every
job_id, one gives the negotiation anchor, none gives nothing."""
from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from app.agents import render_offer_sections


def _job(**kw) -> SimpleNamespace:
    base = dict(
        id=uuid4(), title="PM", company="Acme", location=None, comp_min=None,
        comp_max=None, currency=None, detected_language=None, fit_score=None,
        tier=None, energy_rating=None, notes=None,
    )
    return SimpleNamespace(**{**base, **kw})


def test_no_offers_render_nothing() -> None:
    assert render_offer_sections([]) == []


def test_one_offer_is_the_negotiation_anchor() -> None:
    j = _job(comp_min=90000, comp_max=None, currency="EUR", notes="  remote ok  ")
    text = "\n".join(render_offer_sections([j]))
    assert "## Offer on the table (negotiation anchor)" in text
    assert f"job_id: {j.id}" in text
    assert "comp range: 90000–? EUR" in text
    assert "notes: remote ok" in text
    assert "fit_score" not in text


def test_two_offers_are_the_decision_context() -> None:
    a, b = _job(fit_score=8, tier="A", energy_rating=4), _job(title=None)
    text = "\n".join(render_offer_sections([a, b]))
    assert "## Current job offers (decision context)" in text
    assert f"job_id: {a.id}" in text and f"job_id: {b.id}" in text
    assert "fit_score: 8/10 · tier: A · interest: 4/5" in text
    assert "title: (untitled)" in text
    assert "negotiation anchor" not in text
