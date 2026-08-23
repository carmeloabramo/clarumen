"""Guards on the Stripe webhook route.

Source-inspection rather than a live TestClient, matching the convention in
`tests/api/test_cors_config.py` and `TestWorkerWiring` — booting the app to
assert a transaction boundary would test FastAPI, not the boundary.

Every property here is one whose failure is invisible in production: a lost
event looks exactly like an event that never arrived, and a webhook that is
authenticated by nothing looks exactly like one that is.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

_BILLING_API = Path(__file__).resolve().parents[2] / "app" / "api" / "billing.py"


def _function(name: str) -> ast.AsyncFunctionDef | ast.FunctionDef:
    tree = ast.parse(_BILLING_API.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"no function named {name!r}")


class TestWebhookIsPublicAndSignatureGated:
    def test_the_webhook_takes_no_auth_dependency(self) -> None:
        """Stripe posts server-to-server with no session cookie. An auth
        dependency here would reject every real event — and the failure would
        look like Stripe being down."""
        fn = _function("stripe_webhook")
        names: list[str] = []
        for d in fn.args.defaults:
            if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "Depends":
                inner = d.args[0] if d.args else None
                if isinstance(inner, ast.Name):
                    names.append(inner.id)
        assert "get_db" in names
        forbidden = {"current_account", "current_account_id", "account_in_good_standing",
                     "require_good_standing", "require_admin", "require_paid"}
        assert not (set(names) & forbidden), f"webhook must be public, got {names}"

    def test_the_webhook_reads_the_raw_body(self) -> None:
        """Signature verification runs over the exact bytes Stripe signed, so a
        parsed Pydantic model is useless. This is the codebase's first raw-body
        reader, which is why it is worth pinning."""
        from app.api import billing as billing_api

        src = inspect.getsource(billing_api.stripe_webhook)
        assert "await request.body()" in src
        assert "stripe-signature" in src

    def test_the_webhook_is_async(self) -> None:
        """A sync handler cannot await the body — this is a structural
        requirement, not a style choice."""
        assert isinstance(_function("stripe_webhook"), ast.AsyncFunctionDef)

    def test_the_webhook_is_not_rate_limited(self) -> None:
        """Stripe retries in bursts from rotating IPs, and client_ip() would key
        on the Cloudflare/Render proxy in front of us. A limiter here would
        either throttle legitimate retries or do nothing — signature
        verification is the gate."""
        from app.api import billing as billing_api

        src = inspect.getsource(billing_api.stripe_webhook)
        assert "rate_limit" not in src


class TestIdempotencyTransactionBoundary:
    """The single most important property in the file.

    The marker and the work must commit together. Marking first and committing
    separately loses an event whenever the work fails: the marker survives,
    Stripe retries, and the retry is skipped as a duplicate — so the event
    vanishes with no error anywhere.
    """

    def test_a_handler_failure_rolls_the_marker_back(self) -> None:
        from app.api import billing as billing_api

        src = inspect.getsource(billing_api.stripe_webhook)
        assert "db.rollback()" in src, (
            "without a rollback the idempotency marker survives a failed handler "
            "and the retry is skipped as a duplicate"
        )
        # The rollback must be reachable from the same block that commits.
        apply_at = src.index("apply_event")
        commit_at = src.index("db.commit()")
        rollback_at = src.index("db.rollback()")
        assert apply_at < commit_at < rollback_at

    def test_record_event_once_does_not_commit(self) -> None:
        """It must share the caller's transaction. Committing inside would
        recreate exactly the split this design exists to avoid."""
        from app.services import billing

        # Match the CALL form, not the word — the docstring explains at length
        # why it must not commit, and a substring check would find that prose.
        src = inspect.getsource(billing.record_event_once)
        assert ".commit()" not in src

    def test_record_event_once_is_a_single_conflict_aware_statement(self) -> None:
        """One atomic INSERT ... ON CONFLICT DO NOTHING. A SELECT-then-INSERT
        would let two concurrent deliveries of the same event both win."""
        from app.services import billing

        src = inspect.getsource(billing.record_event_once)
        assert "on_conflict_do_nothing" in src
        assert "select(" not in src

    def test_a_duplicate_returns_200_without_applying(self) -> None:
        """Stripe retrying after a timeout is normal operation, not an error."""
        from app.api import billing as billing_api

        src = inspect.getsource(billing_api.stripe_webhook)
        dup = src.split("record_event_once")[1]
        assert "duplicate" in dup
        assert dup.index("return") < dup.index("apply_event")


class TestFailureModes:
    def test_a_bad_signature_is_400_not_500(self) -> None:
        """400 tells Stripe not to retry. A forged payload will not become valid
        on a second attempt, and retrying it would just repeat the rejection."""
        from app.api import billing as billing_api

        src = inspect.getsource(billing_api.stripe_webhook)
        assert "status_code=400" in src

    def test_an_unhandled_event_type_returns_200(self) -> None:
        """Stripe retries non-2xx. Erroring on an event we simply do not care
        about would generate retries forever."""
        from app.api import billing as billing_api

        src = inspect.getsource(billing_api.stripe_webhook)
        assert "HANDLED_EVENTS" in src
        assert "ignored" in src

    def test_checkout_refuses_comp_accounts(self) -> None:
        """A comp account has nothing to buy, and sending one to Checkout would
        create a Stripe customer for an account whose entitlement Stripe must
        never manage — the exact coupling billing_exempt exists to prevent."""
        from app.api import billing as billing_api

        src = inspect.getsource(billing_api.create_checkout)
        assert "billing_exempt" in src
