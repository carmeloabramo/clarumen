"""Unit tests for the name helpers — derived full `name` from first/last + the
seed-time split. Pure functions, no DB."""

from __future__ import annotations

from app.models.account import compose_full_name, split_full_name


def test_compose_full_name() -> None:
    assert compose_full_name("Jane", "Doe") == "Jane Doe"
    assert compose_full_name("Jane", None) == "Jane"
    assert compose_full_name(None, "Doe") == "Doe"
    assert compose_full_name("  Jane  ", "  Doe ") == "Jane Doe"
    assert compose_full_name(None, None) == ""
    assert compose_full_name("", "") == ""


def test_split_full_name() -> None:
    assert split_full_name("Jane Doe") == ("Jane", "Doe")
    assert split_full_name("Jane") == ("Jane", None)
    assert split_full_name("Maria Del Carmen Garcia") == ("Maria", "Del Carmen Garcia")
    assert split_full_name("  Jane   Doe  ") == ("Jane", "Doe")
    assert split_full_name("") == (None, None)
    assert split_full_name(None) == (None, None)


def test_compose_then_split_roundtrip_for_simple_names() -> None:
    first, last = split_full_name("Jane Doe")
    assert compose_full_name(first, last) == "Jane Doe"
