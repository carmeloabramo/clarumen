"""Deleting an account must close its Stripe customer FIRST (GDPR + billing).

The defect this locks down shipped once and was invisible: `delete_account`
removed the row and the R2 artefacts and never touched Stripe. Two consequences,
both silent:

  1. `stripe_customer_id` lives on the deleted row and is the ONLY join from a
     Stripe event back to an account (`billing._account_for_customer`). Drop the
     row and any live subscription keeps charging the card forever with nothing
     left to reconcile it against.
  2. The Stripe customer object holds the account's email, so it would survive
     an Art. 17 erasure. `Terms.tsx` states that deleting an account "also
     cancels any active subscription" — that has to stay true.

ORDER is the load-bearing part. Closing Stripe *after* the row delete would be
worse than useless: the id is already gone by then. So this asserts the call
happens before `db.delete`, in both deletion paths.

Static AST check rather than a round-trip because the full endpoint needs
Postgres (see tests/api/test_account_export.py's note on PG-only column types);
the behaviour of `close_customer` itself is covered in
tests/services/test_billing.py. The risk here is a refactor quietly moving or
dropping the call, which is precisely what a static guard catches at review time.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]

# Both paths that can destroy an account: the user's own, and an admin's.
DELETION_PATHS = [
    ("app/api/accounts.py", "self-serve deletion"),
    ("app/api/admin.py", "admin hard delete"),
]


def _delete_account_fn(rel: str) -> ast.FunctionDef:
    tree = ast.parse((BACKEND / rel).read_text(encoding="utf-8"))
    fns = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "delete_account"
    ]
    assert len(fns) == 1, f"{rel}: expected exactly one delete_account, found {len(fns)}"
    return fns[0]


def _call_lines(fn: ast.FunctionDef, attr: str, value: str) -> list[int]:
    """Line numbers of every `<something>.<attr>` call whose base matches `value`."""
    out = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == attr:
            base = f.value
            if isinstance(base, ast.Name) and base.id == value:
                out.append(node.lineno)
    return out


@pytest.mark.parametrize("rel,label", DELETION_PATHS)
def test_deletion_closes_the_stripe_customer(rel: str, label: str) -> None:
    fn = _delete_account_fn(rel)
    assert _call_lines(fn, "close_customer", "billing"), (
        f"{label} ({rel}) does not call billing.close_customer. Deleting the row "
        "drops stripe_customer_id, so a live subscription would keep charging "
        "with nothing left to reconcile it against."
    )


@pytest.mark.parametrize("rel,label", DELETION_PATHS)
def test_stripe_is_closed_before_the_row_is_deleted(rel: str, label: str) -> None:
    fn = _delete_account_fn(rel)
    closes = _call_lines(fn, "close_customer", "billing")
    deletes = _call_lines(fn, "delete", "db")
    assert closes, f"{label} ({rel}): no billing.close_customer call"
    assert deletes, f"{label} ({rel}): no db.delete call"
    assert min(closes) < min(deletes), (
        f"{label} ({rel}) closes Stripe at line {min(closes)} but deletes the row "
        f"at line {min(deletes)}. The customer id is gone by then — closing after "
        "the delete cannot work."
    )
