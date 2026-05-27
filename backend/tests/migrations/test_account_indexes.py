"""Static guard on the account-scoped index declarations (Bucket B B9).

AST-walks each affected model file and asserts the named indexes are
declared in ``__table_args__``. Catches the regression class where a
future refactor of a model file silently drops the Index() declaration —
SQLAlchemy autogenerate would then propose a downward migration, which
is exactly the failure mode this test exists to prevent.

Also pins the migration file's existence + revision metadata. Migration
file content is not parsed (the chain-drift tests handle that for prompt
migrations; this one is a plain DDL migration with no _NEW_CONTENT to
verify against).

Same primitive as ``test_account_cascade.py`` and ``test_cors_config.py``
— AST-only, runs anywhere ``ast.parse`` runs, no DB / no app boot
required.
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_MODELS = _BACKEND_ROOT / "app" / "models"
_VERSIONS = _BACKEND_ROOT / "alembic" / "versions"


def _index_names_in_table_args(source: str, class_name: str) -> set[str]:
    """Return the set of `Index("name", ...)` literal names declared
    inside the class's ``__table_args__`` tuple. Walks the AST so we
    don't import the model (model import requires SQLAlchemy + Base
    + psycopg2 in the env, which not every local has).
    """
    tree = ast.parse(source)
    names: set[str] = set()

    for node in ast.walk(tree):
        if not (isinstance(node, ast.ClassDef) and node.name == class_name):
            continue
        for body_node in node.body:
            if not isinstance(body_node, ast.Assign):
                continue
            # Match `__table_args__ = (...)`.
            if not (
                len(body_node.targets) == 1
                and isinstance(body_node.targets[0], ast.Name)
                and body_node.targets[0].id == "__table_args__"
            ):
                continue
            if not isinstance(body_node.value, ast.Tuple):
                continue
            for elt in body_node.value.elts:
                if not isinstance(elt, ast.Call):
                    continue
                # Match `Index(...)` calls. The first positional arg is
                # the index name.
                func = elt.func
                if isinstance(func, ast.Name) and func.id == "Index" and elt.args:
                    first = elt.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        names.add(first.value)
    return names


def test_job_model_declares_b9_indexes() -> None:
    src = (_MODELS / "job.py").read_text(encoding="utf-8")
    names = _index_names_in_table_args(src, "Job")
    assert "ix_jobs_account_created" in names, (
        "Job.__table_args__ missing ix_jobs_account_created — "
        "covers the primary list-endpoint path + bare account_id lookups"
    )
    assert "ix_jobs_account_status" in names, (
        "Job.__table_args__ missing ix_jobs_account_status — "
        "covers the status-filter path at api/jobs.py"
    )


def test_coach_session_model_declares_b9_index() -> None:
    src = (_MODELS / "coach_session.py").read_text(encoding="utf-8")
    names = _index_names_in_table_args(src, "CoachSession")
    assert "ix_coach_sessions_account_status_context" in names, (
        "CoachSession.__table_args__ missing "
        "ix_coach_sessions_account_status_context — covers the "
        "resume-by-context path at api/coach.py:130-131"
    )


def test_migration_0102_file_exists_with_correct_revision_metadata() -> None:
    """Pin that the migration file itself exists at the expected slot
    and that its revision metadata correctly chains onto 0101."""
    path = _VERSIONS / "0102_account_indexes.py"
    assert path.exists(), "migration 0102_account_indexes.py is missing"

    tree = ast.parse(path.read_text(encoding="utf-8"))
    metadata: dict[str, str | None] = {"revision": None, "down_revision": None}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            if isinstance(tgt, ast.Name) and tgt.id in metadata:
                if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    metadata[tgt.id] = node.value.value

    assert metadata["revision"] == "0102", (
        f"migration 0102 revision metadata wrong: got {metadata['revision']!r}"
    )
    assert metadata["down_revision"] == "0101", (
        f"migration 0102 down_revision wrong: got {metadata['down_revision']!r} "
        "(should chain from auth_sessions migration 0101)"
    )
