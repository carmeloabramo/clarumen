"""Validation guards on the comp fields added to `JobUpdate`.

Comp (`comp_min` / `comp_max` / `currency`) became user-editable so a user
can record a salary range the job ad omitted. The model validator carries
the only real logic, so it is tested directly (no DB / no app boot):

1. A valid range is accepted and currency is normalized to uppercase.
2. An inverted range (`comp_min > comp_max`) is rejected.
3. Negative comp is rejected (`ge=0`).
4. A blank / whitespace currency collapses to None so `exclude_none` drops
   it rather than writing "" over the column.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

# Importing app.api.jobs transitively imports app.agents -> anthropic. The
# SDK isn't installed in every dev env (the coach guard tests are AST-only
# for the same reason), so skip cleanly there; CI has the SDK and runs the
# real behavioral assertions below.
pytest.importorskip("anthropic")

from app.api.jobs import JobUpdate  # noqa: E402  (after importorskip guard)


def test_valid_comp_range_accepted_and_currency_uppercased() -> None:
    m = JobUpdate(comp_min=80000, comp_max=95000, currency="eur")
    assert m.comp_min == 80000
    assert m.comp_max == 95000
    assert m.currency == "EUR"


def test_single_bound_is_allowed() -> None:
    # Only a floor ("from €90k") or only a ceiling ("up to €90k") is valid —
    # the inverted-range check only fires when both bounds are present.
    assert JobUpdate(comp_min=90000).comp_max is None
    assert JobUpdate(comp_max=90000).comp_min is None


def test_inverted_range_rejected() -> None:
    with pytest.raises(ValidationError):
        JobUpdate(comp_min=95000, comp_max=80000)


def test_negative_comp_rejected() -> None:
    with pytest.raises(ValidationError):
        JobUpdate(comp_min=-1)


def test_blank_currency_collapses_to_none() -> None:
    assert JobUpdate(currency="   ").currency is None


def test_omitted_comp_stays_none() -> None:
    # The common notes-only PATCH must not invent comp values.
    m = JobUpdate(notes="met the hiring manager")
    assert m.comp_min is None and m.comp_max is None and m.currency is None
