"""The ORM models match the migrated schema exactly (`alembic check`).

Before Dec 2026 about 150 differences had piled up: naive DateTime() models
over TIMESTAMPTZ columns, indexes and CHECKs that existed only in
migrations, and four "one row per account" tables whose UNIQUE constraint
existed only in the model. Autogenerate was unusable and the last one was a
latent 500. This keeps the two in step.
"""
from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

import app.models  # noqa: F401  (registers every model)
from app.db import Base, engine

pytestmark = pytest.mark.pg_integration


def test_models_match_migrated_schema() -> None:
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        diffs = compare_metadata(ctx, Base.metadata)
    assert diffs == [], f"Models and migrations disagree: {diffs}"
