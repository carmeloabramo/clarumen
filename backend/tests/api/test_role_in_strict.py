"""`RoleIn` rejects unknown fields (`app/api/career_base.py`).

Closes a TODO dated 2026-06-15. The model carried `extra="ignore"` so that
frontend bundles cached from before commit a57d145 — which still sent an inline
`achievements` list — kept working through the Phase E slice-5 transition. Two
months and many build hashes later that condition is satisfied, and the live
client (`RolePayload` in `components/RoleEditModal.tsx`) is TypeScript-enforced
to exactly the field set asserted below.

Why this is worth a test rather than a one-line flip: `extra="ignore"` is also
Pydantic's *default*, so the guard is not "don't delete this line" but "don't
let it drift back". The failure mode it prevents is the quiet one — a client
sends `sumary`, gets a `200`, and the summary is silently unchanged. The request
looks accepted and is not.

Pure model tests: no TestClient, no DB. `RoleIn` is a Pydantic model and its
validation behaviour is the whole subject.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api.career_base import RoleIn

_VALID = {
    "company": "Acme",
    "title": "Staff Engineer",
    "start_date": "2020-01-01",
    "end_date": None,
    "location": "Berlin",
    "employment_type": "full-time",
    "summary": "Led the payments platform rebuild.",
}


def test_valid_payload_still_parses() -> None:
    """The seven keys the live client sends must keep working — this is the
    regression guard on the change itself, not on the strictness."""
    role = RoleIn(**_VALID)
    assert role.company == "Acme"
    assert role.employment_type == "full-time"


class TestUnknownFieldsAreRejected:
    def test_legacy_achievements_field_now_422s(self) -> None:
        """The specific field the old `extra="ignore"` existed to tolerate."""
        with pytest.raises(ValidationError) as exc:
            RoleIn(**_VALID, achievements=["shipped a thing"])
        assert "achievements" in str(exc.value)

    def test_misspelled_field_is_rejected_rather_than_dropped(self) -> None:
        """The case that motivated the change. Under `extra="ignore"` this
        parsed fine and `summary` silently kept its old value — a 200 for a
        request that did not do what the caller asked."""
        payload = {k: v for k, v in _VALID.items() if k != "summary"}
        with pytest.raises(ValidationError):
            RoleIn(**payload, sumary="typo lands in the void")

    def test_error_names_the_offending_field(self) -> None:
        """A 422 that does not say which field is barely better than a silent
        drop — the caller still cannot tell what went wrong."""
        with pytest.raises(ValidationError) as exc:
            RoleIn(**_VALID, unexpected_field=1)
        err = exc.value.errors()[0]
        assert err["type"] == "extra_forbidden"
        assert "unexpected_field" in err["loc"]


def test_required_field_validation_is_unaffected() -> None:
    """`extra="forbid"` must not disturb ordinary required-field behaviour."""
    payload = {k: v for k, v in _VALID.items() if k != "company"}
    with pytest.raises(ValidationError) as exc:
        RoleIn(**payload)
    assert exc.value.errors()[0]["type"] == "missing"


def test_extractor_shaped_entry_needs_filtering_not_leniency() -> None:
    """The regression this change nearly shipped, pinned in both directions.

    `RoleIn` has a second caller: `_extract_roles_into_db` feeds it LLM
    extractor output, which legitimately carries an `achievements` key
    (consumed separately and persisted as Achievement rows). Passing that
    straight into a strict model raises, and the call site swallows
    ValidationError into `skipped += 1` — so every role would have vanished on
    import with no error surfaced anywhere.

    `test_career_base_extract.py::test_extract_flushes_role_before_its_achievements`
    covers the integration path. This pins the *reason*, so the coupling
    survives that test being renamed or rewritten.
    """
    entry = {**_VALID, "achievements": [{"text": "Shipped X", "metric": "5"}]}

    # Unfiltered — this is what broke.
    with pytest.raises(ValidationError):
        RoleIn(**entry)

    # Filtered to the model's own fields — this is the fix at the call site.
    filtered = {k: v for k, v in entry.items() if k in RoleIn.model_fields}
    assert RoleIn(**filtered).company == "Acme"
