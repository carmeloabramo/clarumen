"""Tests for extracting education + credentials from the imported CV.

Covers the v3 extractor parsing (object + bare-array back-compat), the seed-only
persist gate, and the retroactive endpoint's empty-content no-op. Pure / fake
session — the full LLM round-trip runs against Postgres in CI.
"""

from __future__ import annotations

from uuid import uuid4

from app.agents import enrich
from app.api import background as bg


# ── extractor parsing ────────────────────────────────────────────────────────
def test_extract_parses_object(monkeypatch) -> None:
    monkeypatch.setattr(enrich, "get_prompt", lambda db, kind: "sys")
    monkeypatch.setattr(
        enrich,
        "call",
        lambda *a, **k: '{"roles": [{"company": "A"}], '
        '"education": [{"institution": "MIT"}], "credentials": []}',
    )
    out = enrich.extract_career_base_from_md(None, uuid4(), "md")
    assert out["roles"] == [{"company": "A"}]
    assert out["education"] == [{"institution": "MIT"}]
    assert out["credentials"] == []


def test_extract_bare_array_backcompat(monkeypatch) -> None:
    # v2 prompt (or a cached response) returns a bare array of roles.
    monkeypatch.setattr(enrich, "get_prompt", lambda db, kind: "sys")
    monkeypatch.setattr(enrich, "call", lambda *a, **k: '[{"company": "A"}]')
    out = enrich.extract_career_base_from_md(None, uuid4(), "md")
    assert out["roles"] == [{"company": "A"}]
    assert out["education"] == []
    assert out["credentials"] == []


# ── seed-only persist gate ───────────────────────────────────────────────────
class _Res:
    def __init__(self, row: object) -> None:
        self._row = row

    def first(self) -> object:
        return self._row


class _FakeDB:
    """`.execute(...).first()` drives the _has_rows emptiness check."""

    def __init__(self, *, existing: bool = False) -> None:
        self._existing = existing
        self.added: list[object] = []

    def execute(self, *_a: object, **_k: object) -> _Res:
        return _Res(("x",) if self._existing else None)

    def add(self, obj: object) -> None:
        self.added.append(obj)


def test_persist_education_seeds_when_empty_and_skips_invalid() -> None:
    db = _FakeDB(existing=False)
    n = bg._persist_extracted_education(
        db,
        uuid4(),
        [
            {"institution": "MIT", "degree": "BSc"},
            {"institution": "", "degree": "bad"},  # institution required → skipped
            "not-a-dict",
        ],
    )
    assert n == 1
    assert len(db.added) == 1


def test_persist_education_skips_when_table_nonempty() -> None:
    db = _FakeDB(existing=True)
    n = bg._persist_extracted_education(db, uuid4(), [{"institution": "MIT"}])
    assert n == 0
    assert db.added == []


def test_persist_empty_input_does_not_query() -> None:
    class _Boom:
        def execute(self, *a: object, **k: object) -> object:
            raise AssertionError("must short-circuit before querying")

        def add(self, *a: object, **k: object) -> None:
            raise AssertionError("must not add")

    assert bg._persist_extracted_education(_Boom(), uuid4(), []) == 0
    assert bg._persist_extracted_credentials(_Boom(), uuid4(), None) == 0


def test_persist_credentials_validates_kind_and_url() -> None:
    db = _FakeDB(existing=False)
    n = bg._persist_extracted_credentials(
        db,
        uuid4(),
        [
            {"kind": "certification", "name": "AWS SAA"},
            {"kind": "degree", "name": "bad kind"},  # kind not in enum → skipped
            {"kind": "course", "name": "Intro ML", "url": "not a url"},  # bad url → skipped
        ],
    )
    assert n == 1
    assert len(db.added) == 1


# ── retroactive endpoint ─────────────────────────────────────────────────────
def test_retroactive_empty_content_is_noop(monkeypatch) -> None:
    monkeypatch.setattr(bg.rate_limit, "check", lambda *a, **k: None)

    class _DocRes:
        def scalar_one_or_none(self) -> object:
            return None  # no CareerBaseDoc / empty

    class _DB:
        def execute(self, *a: object, **k: object) -> _DocRes:
            return _DocRes()

    res = bg.extract_background_from_career_base(aid=uuid4(), _sub=uuid4(), db=_DB())  # type: ignore[arg-type]
    assert res.education_created == 0
    assert res.credentials_created == 0
