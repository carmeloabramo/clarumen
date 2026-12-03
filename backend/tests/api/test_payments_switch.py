"""PAYMENTS_ENABLED (free beta, 2026-12-03): checkout refuses while it is off,
before anything reaches Stripe, whatever keys are configured. The portal is not
gated, so an existing subscriber can always cancel."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import billing as billing_api
from app.config import settings


def test_default_is_off() -> None:
    assert settings.model_fields["payments_enabled"].default is False


def test_checkout_refuses_when_off(monkeypatch) -> None:
    monkeypatch.setattr(settings, "payments_enabled", False)
    called = []
    monkeypatch.setattr(
        billing_api.billing, "create_checkout_session", lambda *a, **k: called.append(1)
    )
    body = billing_api.CheckoutBody(plan="pro_monthly", immediate_performance_requested=True)
    acct = SimpleNamespace(billing_exempt=False)
    with pytest.raises(HTTPException) as e:
        billing_api.create_checkout(body, account=acct, db=None)  # type: ignore[arg-type]
    assert e.value.status_code == 503
    assert not called
