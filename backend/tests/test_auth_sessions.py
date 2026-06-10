"""Smoke tests for the auth_sessions surface (Bucket B B4).

Static checks on the migration, ORM model file, router decorators, and
the cookie-salt cutover invariant. Pure-AST + small-import strategy so
the suite runs in the local env without `email-validator` (which prod
has via `pydantic[email]` but the dev install lacks).

Full integration tests (real DB + HTTP client + cookie round-trip)
need fixtures that don't exist in this codebase yet — when that
infrastructure lands, deeper tests for revoke / revoke-all /
idle-timeout / cascade-on-account-delete should follow the same
pattern as `tests/agents/` integration tests.

This file covers:
- The migration file parses + declares the expected revision metadata.
- The migration declares every column the ORM model relies on.
- The ORM model source declares the expected columns + FK + indexes.
- The auth.py source registers the three new session-management routes.
- The legacy v1 cookie decoder still works (cutover settle window).
- The cookie salt actually bumped (v1 cookies cannot decode under v2).
"""
from __future__ import annotations

import ast
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MODELS_DIR = Path(__file__).resolve().parent.parent / "app" / "models"
API_DIR = Path(__file__).resolve().parent.parent / "app" / "api"


def test_migration_0101_metadata() -> None:
    """0101 declares the expected revision + down_revision.

    Rebased from 0099 to 0101 at merge time — PR 5b's migrations 0099 +
    0100 landed in parallel on a different branch.
    """
    path = MIGRATIONS_DIR / "0101_auth_sessions.py"
    assert path.exists(), "migration 0101 not found"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    rev: str | None = None
    down: str | None = None
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            if name == "revision" and isinstance(node.value, ast.Constant):
                rev = node.value.value
            elif name == "down_revision" and isinstance(node.value, ast.Constant):
                down = node.value.value
    assert rev == "0101", f"revision mismatch: {rev!r}"
    assert down == "0100", f"down_revision mismatch: {down!r}"


def test_migration_0101_creates_auth_sessions_table() -> None:
    """0101 source mentions every column the ORM model relies on."""
    body = (MIGRATIONS_DIR / "0101_auth_sessions.py").read_text(encoding="utf-8")
    # Table + every column the AuthSession ORM model declares.
    assert 'create_table(\n        "auth_sessions"' in body
    for col in (
        '"id"',
        '"account_id"',
        '"created_at"',
        '"last_seen_at"',
        '"revoked_at"',
        '"ua"',
        '"ip"',
    ):
        assert col in body, f"column {col} missing from 0101"
    # CHECK constraint
    assert 'revoked_at IS NULL OR revoked_at >= created_at' in body
    # Both indexes
    assert "ix_auth_sessions_account_created" in body
    assert "ix_auth_sessions_last_seen" in body
    # FK cascade
    assert 'ondelete="CASCADE"' in body


def test_auth_session_model_source_shape() -> None:
    """The ORM model source declares the expected columns + FK + indexes.

    AST check rather than `from app.models.auth_session import AuthSession`
    so we don't transitively pull in pydantic[email] in the local env.
    """
    body = (MODELS_DIR / "auth_session.py").read_text(encoding="utf-8")
    assert '__tablename__ = "auth_sessions"' in body
    # Every column the schema migration declares
    for col in (
        "id: Mapped[UUID]",
        "account_id: Mapped[UUID]",
        "created_at: Mapped[datetime]",
        "last_seen_at: Mapped[datetime]",
        "revoked_at: Mapped[datetime | None]",
        "ua: Mapped[str | None]",
        "ip: Mapped[str | None]",
    ):
        assert col in body, f"column declaration {col!r} missing from auth_session.py"
    # FK on account_id → accounts.id with CASCADE
    assert 'ForeignKey("accounts.id", ondelete="CASCADE")' in body
    # CHECK constraint
    assert "ck_auth_sessions_revoked_after_created" in body
    # Both indexes
    assert '"ix_auth_sessions_account_created"' in body
    assert '"ix_auth_sessions_last_seen"' in body


def test_auth_router_registers_session_endpoints() -> None:
    """The three new endpoints decorate handler functions in auth.py.

    AST scan instead of importing the router so the test doesn't
    transitively pull in pydantic[email] in the local env.
    """
    body = (API_DIR / "auth.py").read_text(encoding="utf-8")
    # GET /sessions (paths in @router decorators are router-prefix-relative,
    # i.e. without "/auth")
    assert '@router.get("/sessions"' in body
    # DELETE /sessions/{session_id}
    assert '@router.delete("/sessions/{session_id}"' in body
    # POST /sessions/revoke-all
    assert '@router.post("/sessions/revoke-all"' in body


def test_session_cookie_v2_salt_bumped() -> None:
    """A token signed on the legacy v1 salt MUST NOT decode under v2.

    This is the cutover invariant: the salt bump from `account-session`
    to `account-session-v2` is what forces every v1 cookie to fail
    validation, which is the mechanism that makes the new sessions-table
    check mandatory rather than optional. If this test ever fails, the
    cutover protection is broken.

    The v1 encoder/decoder were deleted in the Batch 6 cleanup (no live
    caller; the forced rotation made every real v1 cookie unverifiable
    anyway), so the v1 token is built with an inline serializer on the
    old salt.
    """
    from itsdangerous import URLSafeSerializer

    from app.config import settings
    from app.services.session import decode_session, encode_session

    legacy_v1 = URLSafeSerializer(settings.session_secret, salt="account-session")

    # v1-salted cookie must not decode under v2
    v1_token = legacy_v1.dumps({"account_id": "00000000-0000-0000-0000-000000000001"})
    assert decode_session(v1_token) is None, (
        "v1 cookie decoded under v2 salt — cutover protection broken"
    )

    # v2 cookie round-trips under v2
    v2_token = encode_session("11111111-1111-1111-1111-111111111111")
    assert decode_session(v2_token) == "11111111-1111-1111-1111-111111111111"
