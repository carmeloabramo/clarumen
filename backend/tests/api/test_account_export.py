"""Regression coverage for GET /accounts/me/export's JSON serializer.

No prior test touched this endpoint at all — `_json_serial` handled `datetime`
but not plain `date`, and every education/credential/volunteering/patent Date
column (docs/02-data-model.md's month-precision columns) holds a `date`, not a
`datetime`. `date` is not a subclass of `datetime`, so any account with one of
those fields set raised an uncaught `TypeError` inside `json.dumps`, surfaced
to the client as an unhandled 500. Full endpoint round-trips need Postgres
(the models use PG-only types — see test_background_api.py's note), so this
covers the pure serializer directly, plus a dict shaped like the endpoint's
real payload to prove the whole `json.dumps(..., default=_json_serial)` call
doesn't blow up on a realistic education/credential/volunteering/patent row.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.api.accounts import _json_serial


def test_json_serial_handles_plain_date() -> None:
    assert _json_serial(date(2020, 6, 1)) == "2020-06-01"


def test_json_serial_handles_datetime() -> None:
    dt = datetime(2020, 6, 1, 12, 30)
    assert _json_serial(dt) == dt.isoformat()


def test_json_serial_handles_uuid_and_decimal() -> None:
    u = uuid4()
    assert _json_serial(u) == str(u)
    assert _json_serial(Decimal("12.5")) == 12.5


def test_json_serial_still_raises_on_unknown_type() -> None:
    with pytest.raises(TypeError):
        _json_serial(object())


def test_export_payload_with_date_fields_serializes() -> None:
    # Shaped like the education/credential/volunteering/patent dicts built in
    # export_account — the exact shape that used to raise before the fix.
    payload = {
        "education": [
            {"institution": "MIT", "start_date": date(2016, 9, 1), "end_date": date(2020, 6, 1)}
        ],
        "credentials": [
            {"name": "AWS SAA", "issue_date": date(2022, 1, 1), "expiry_date": None}
        ],
        "volunteering": [
            {"organization": "Red Cross", "start_date": date(2019, 3, 1), "end_date": None}
        ],
        "patents": [{"title": "X", "filing_date": date(2021, 5, 1), "grant_date": None}],
    }
    content = json.dumps(payload, default=_json_serial)
    reparsed = json.loads(content)
    assert reparsed["education"][0]["start_date"] == "2016-09-01"
    assert reparsed["patents"][0]["filing_date"] == "2021-05-01"


# ── Schema v3 (plan Step 2, 2026-09-06) ─────────────────────────────────────

import ast  # noqa: E402
from pathlib import Path  # noqa: E402

_EXPORT_SRC = (Path(__file__).resolve().parents[2] / "app" / "api" / "accounts.py").read_text(
    encoding="utf-8"
)


def test_export_schema_is_v8_with_memory_sharing_signals_and_preferences() -> None:
    tree = ast.parse(_EXPORT_SRC)
    fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "export_account"
    )
    src = ast.unparse(fn)
    assert "'schema_version': 10" in src, "v10: withdrawal_requests removed (0298)"
    for key in (
        "'notes'", "'other_test_results'",
        "'coach_memory'", "'coach_commitments'", "'outcome_reason'", "'rejected_at'",
        # v4 (2026-11-14): the recipients of the data — Art. 15(1)(c).
        "'coach_sharing'", "'share_profile'", "'share_strategy'", "'share_search'",
        # v5 (2026-12-05): memory dates, migration 0225.
        "'observed_at'", "'valid_until'",
        # v6 (2026-12-05): cross-tab learning ledger + switch, migration 0226.
        "'profile_signals'", "'consumed_at'", "'profile_learning'",
        # v7 (2026-12-05): preferences layer, migration 0227.
        "'profile_preferences'", "'resolved_at'",
    ):
        assert key in src, f"export must carry {key}"


def test_export_memory_rows_serialize() -> None:
    payload = {
        "schema_version": 3,
        "coach_memory": [
            {
                "context": "_core", "text": "Prefers small teams", "pinned": True,
                "created_at": datetime(2026, 9, 6, 10, 0),
                "updated_at": datetime(2026, 9, 6, 10, 0),
            }
        ],
        "coach_commitments": [
            {
                "context": "coach", "next_step": "Email my manager", "status": "reviewed",
                "review_kind": "done", "created_at": datetime(2026, 9, 1),
                "resolved_at": datetime(2026, 9, 6),
            }
        ],
    }
    reparsed = json.loads(json.dumps(payload, default=_json_serial))
    assert reparsed["coach_memory"][0]["pinned"] is True
    assert reparsed["coach_commitments"][0]["review_kind"] == "done"
