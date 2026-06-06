"""seed platform_config daily budgets from legacy env vars

Revision ID: 0115
Revises: 0114
Create Date: 2026-05-29

One-time backfill. Until now the per-account / global daily LLM budget caps lived
in env vars (``LLM_PROFILE_DAILY_BUDGET_CENTS`` / ``LLM_ACCOUNT_DAILY_BUDGET_CENTS``
and ``LLM_DAILY_BUDGET_CENTS``), read as a runtime fallback in
``app/services/budget.py`` when the ``platform_config`` DB row was 0. That made the
cap invisible to the admin Settings panel and impossible to override from the UI
(``0`` in the DB silently fell through to the env value).

The DB row is now the single source of truth (see the 2026-05-29 ADR). This
migration copies whatever the env vars currently hold into ``platform_config``
row 1 -- but only where the column is still 0 -- so existing deployments keep their
current effective cap. After this, the env vars are bootstrap-only and ignored at
runtime; admins manage the cap in ``/admin/settings``.

Downgrade is a deliberate no-op: this is a data backfill, not a schema change, and
the operator may have since edited the value in the admin panel -- resetting it to
0 would be wrong.
"""
import os
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0115"
down_revision: str | None = "0114"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _env_int(*names: str) -> int:
    """First env var in *names* that parses to an int, else 0."""
    for name in names:
        raw = os.environ.get(name)
        if raw is None:
            continue
        try:
            return int(raw)
        except ValueError:
            continue
    return 0


def upgrade() -> None:
    account_cents = _env_int(
        "LLM_ACCOUNT_DAILY_BUDGET_CENTS", "LLM_PROFILE_DAILY_BUDGET_CENTS"
    )
    global_cents = _env_int("LLM_DAILY_BUDGET_CENTS")

    bind = op.get_bind()
    # Parameterised UPDATEs (never raw-interpolate, even int-cast values -- this
    # migration is a template others will copy). The outer `> 0` guard means an
    # unset/0 env var skips the UPDATE entirely (correct for a fresh install with
    # no caps); the `= 0` WHERE clause seeds only columns still at the default so
    # an admin-set value is never clobbered.
    if account_cents > 0:
        bind.execute(
            sa.text(
                "UPDATE platform_config SET account_daily_budget_cents = :v "
                "WHERE id = 1 AND account_daily_budget_cents = 0"
            ),
            {"v": account_cents},
        )
    if global_cents > 0:
        bind.execute(
            sa.text(
                "UPDATE platform_config SET global_daily_budget_cents = :v "
                "WHERE id = 1 AND global_daily_budget_cents = 0"
            ),
            {"v": global_cents},
        )


def downgrade() -> None:
    # Intentional no-op -- see module docstring. Reverting the seeded values to 0
    # would discard a cap the operator may rely on (or have since edited).
    pass
