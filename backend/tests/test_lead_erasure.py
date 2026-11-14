"""Account erasure must also purge lead rows, which the FK cascade cannot reach.

`access_requests` deliberately has **no** foreign key to `accounts` — the
submitter is unauthenticated and usually has no account (see the model
docstring). The consequence, found 2026-08-25 while rewriting the privacy
policy: someone who filled in a lead form on `/for-coaches` and later signed up
with the same address would have their name, email and message survive an
erasure that told them everything was gone.

`tests/test_account_cascade.py` cannot catch this — it walks
`ForeignKey("accounts.id")` declarations, and the whole point here is that there
is no such declaration. So this is a source-level guard on both delete paths
instead, in the same static style, and for the same reason: the test suite runs
on SQLite (`conftest.py`), which does not enforce ON DELETE clauses anyway.
"""

from __future__ import annotations

import ast
from pathlib import Path

_API = Path(__file__).resolve().parents[1] / "app" / "api"

# Both erasure paths, kept deliberately in parity by the codebase.
_DELETE_PATHS = {
    "accounts.py": "delete_account",
    "admin.py": "delete_account_admin",
}


def _function_source(filename: str, *, containing: str) -> str:
    """Return the source of the delete handler in `filename`.

    Located by body content rather than by name, because the handler names have
    changed before and a rename should not silently disable this guard.
    """
    source = (_API / filename).read_text(encoding="utf-8")
    tree = ast.parse(source)
    lines = source.splitlines()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        if containing in body and "delete_prefix" in body:
            return body
    raise AssertionError(
        f"{filename}: no delete handler containing {containing!r} — did the erasure path move?"
    )


class TestBothErasurePathsPurgeLeads:
    def test_self_serve_delete_purges_access_requests(self) -> None:
        body = _function_source("accounts.py", containing="AccessRequest")
        assert "AccessRequest.email" in body, (
            "self-serve erasure must match lead rows on email — there is no FK to use"
        )

    def test_admin_delete_purges_access_requests(self) -> None:
        body = _function_source("admin.py", containing="AccessRequest")
        assert "AccessRequest.email" in body, (
            "admin erasure must mirror the self-serve path; the codebase keeps them in parity"
        )

    def test_both_paths_import_the_model(self) -> None:
        for filename in _DELETE_PATHS:
            source = (_API / filename).read_text(encoding="utf-8")
            assert "from app.models.access_request import AccessRequest" in source, filename


class TestTheGapIsRealAndStaysDocumented:
    def test_access_request_still_has_no_account_fk(self) -> None:
        """If a FK is ever added, the cascade handles this and the manual purge
        above becomes redundant — at which point this test should fail loudly so
        someone removes the duplication rather than leaving both."""
        model = (
            Path(__file__).resolve().parents[1] / "app" / "models" / "access_request.py"
        ).read_text(encoding="utf-8")
        assert 'ForeignKey("accounts.id"' not in model, (
            "access_requests gained an account FK — delete the manual purge in "
            "accounts.py and admin.py, the cascade now covers it"
        )


class TestBothErasurePathsBlankFlaggedText:
    """Pre-launch audit #8: injection-filter flags survive the account on
    purpose, but the user's own text in `raw_value` must not."""

    def test_self_serve_delete_erases_flag_text(self) -> None:
        body = _function_source("accounts.py", containing="AccessRequest")
        assert "injection_filter.erase_for_account(" in body
        assert body.index("erase_for_account(") < body.index("db.commit()")

    def test_admin_delete_erases_flag_text(self) -> None:
        body = _function_source("admin.py", containing="AccessRequest")
        assert "injection_filter.erase_for_account(" in body
        assert body.index("erase_for_account(") < body.index("db.commit()")
