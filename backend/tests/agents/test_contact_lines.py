"""Unit tests for `_contact_lines` — the CV-header contact block builder.

Pure function (no DB): renders an account's non-empty contact fields as
`Label: value` lines for _strategy_context. Empty/whitespace/None fields are
skipped; values are stripped.
"""

from __future__ import annotations

from app.agents import _contact_lines


class _Acct:
    """Minimal stand-in exposing the contact attributes _contact_lines reads."""

    def __init__(self, **kw: object) -> None:
        for attr in ("name", "email", "phone", "location", "linkedin_url", "website"):
            setattr(self, attr, kw.get(attr))


def test_none_account_yields_no_lines() -> None:
    assert _contact_lines(None) == []


def test_skips_empty_and_whitespace_fields() -> None:
    a = _Acct(
        name="Jane Doe",
        email="jane@example.com",
        phone="",
        location="   ",
        linkedin_url=None,
        website="jane.dev",
    )
    lines = _contact_lines(a)
    assert "Name: Jane Doe" in lines
    assert "Email: jane@example.com" in lines
    assert "Website: jane.dev" in lines
    assert all("Phone" not in ln for ln in lines)
    assert all("Location" not in ln for ln in lines)
    assert all("LinkedIn" not in ln for ln in lines)


def test_values_are_stripped() -> None:
    a = _Acct(name="  Jane  ", email="jane@example.com", phone="  +1 555  ")
    lines = _contact_lines(a)
    assert "Name: Jane" in lines
    assert "Phone: +1 555" in lines
