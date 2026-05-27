"""Static guard on account-scoped FK ondelete semantics (Bucket A A4).

GDPR Art. 17 (right to erasure) requires that deleting an account leaves no
residue across the dependent tables. The codebase relies entirely on
Postgres ON DELETE CASCADE / SET NULL declared at the schema layer — there
is no Python-side row-walker in `accounts.py::delete_account` that scans
every child table.

That works as long as EVERY model with an `account_id` FK declares one of
the allowed ondelete behaviours. The risk class this test closes: a new
model lands with `ForeignKey("accounts.id")` and no `ondelete=` argument,
which Postgres treats as NO ACTION and silently leaves orphan rows post-
delete. The static check catches it at PR-review time.

This is a static analysis (AST walk of ORM model files), not a Postgres
runtime test, because the test suite uses SQLite (`conftest.py` sets
`DB_URL=sqlite:///:memory:`) which does not enforce ON DELETE clauses by
default. A runtime variant is queued for the pre-UAT restore drill — see
`docs/06-auth.md` "Cascade verification" section.

Convention enforced:

  - Every `ForeignKey("accounts.id", ...)` MUST declare `ondelete=`.
  - Allowed values: "CASCADE" (the default expectation), "SET NULL"
    (for analytics-style tables where the row outlives the account),
    "RESTRICT" (for moderation-queue rows that admins must explicitly
    process before the account can be deleted).
  - Anything else fails the test.

If a future model genuinely needs a different semantic, update
`_ALLOWED_ONDELETE` AND add a comment in the model file explaining why.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

MODELS_DIR = Path(__file__).resolve().parent.parent / "app" / "models"

_ALLOWED_ONDELETE = {"CASCADE", "SET NULL", "RESTRICT"}


def _find_fk_calls(tree: ast.AST) -> list[tuple[ast.Call, str | None]]:
    """Return [(call_node, ondelete_value | None)] for every ForeignKey(...)
    call that targets `accounts.id` in the AST.
    """
    found: list[tuple[ast.Call, str | None]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        # Match bare `ForeignKey(...)` and `sa.ForeignKey(...)`.
        is_fk = (
            (isinstance(func, ast.Name) and func.id == "ForeignKey")
            or (isinstance(func, ast.Attribute) and func.attr == "ForeignKey")
        )
        if not is_fk:
            continue
        # First positional arg must be a string literal pointing at accounts.id
        if not node.args:
            continue
        first = node.args[0]
        target = first.value if isinstance(first, ast.Constant) else None
        if not isinstance(target, str) or target != "accounts.id":
            continue
        # Find ondelete kwarg
        ondelete: str | None = None
        for kw in node.keywords:
            if kw.arg == "ondelete" and isinstance(kw.value, ast.Constant):
                ondelete = kw.value.value
                break
        found.append((node, ondelete))
    return found


def _iter_account_fks() -> list[tuple[str, int, str | None]]:
    """Walk every .py file under backend/app/models/ and yield
    (relative_path, lineno, ondelete_value) for each accounts.id FK.
    """
    rows: list[tuple[str, int, str | None]] = []
    for path in sorted(MODELS_DIR.glob("*.py")):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for call, ondelete in _find_fk_calls(tree):
            rows.append((path.name, call.lineno, ondelete))
    return rows


def test_every_account_fk_declares_ondelete() -> None:
    """Every ForeignKey('accounts.id', ...) must carry an explicit ondelete."""
    fks = _iter_account_fks()
    assert fks, "Expected at least one accounts.id FK across the model package"
    missing = [(p, ln) for (p, ln, od) in fks if od is None]
    assert not missing, (
        "ForeignKey('accounts.id', ...) calls without an explicit ondelete= "
        "argument leave orphan rows on account deletion (GDPR Art. 17 risk). "
        f"Missing at: {missing}"
    )


def test_every_account_fk_uses_allowed_ondelete() -> None:
    """ondelete must be CASCADE, SET NULL, or RESTRICT."""
    fks = _iter_account_fks()
    bad = [(p, ln, od) for (p, ln, od) in fks if od not in _ALLOWED_ONDELETE]
    assert not bad, (
        f"ondelete= values must be one of {sorted(_ALLOWED_ONDELETE)}. "
        f"Offenders: {bad}"
    )


@pytest.mark.parametrize(
    "expected_files",
    [
        [
            "account.py",  # MagicToken
            "achievement.py",
            "api_write_flag.py",
            "auth_event.py",
            "auth_session.py",
            "career_role.py",
            "coach_extraction.py",
            "coach_memory.py",
            "coach_session.py",
            "event.py",
            "feedback.py",
            "job.py",
            "linkedin_profile.py",
            "mock_interview.py",
            "mood.py",
            "reflection.py",
            "refusal.py",
            "strategy.py",
            "usage.py",
        ]
    ],
)
def test_no_account_scoped_model_was_silently_dropped(expected_files: list[str]) -> None:
    """Pin the set of files known to FK accounts.id so a future refactor that
    silently removes one of them (and thus its cascade behaviour) is caught.
    """
    fks = _iter_account_fks()
    files_with_fks = {p for (p, _, _) in fks}
    missing = set(expected_files) - files_with_fks
    assert not missing, (
        "Files previously declaring an accounts.id FK no longer do: "
        f"{sorted(missing)}. Confirm the column was renamed (not silently "
        "removed) and update the expected list."
    )
