"""Model lab routes on real Postgres: a run resolves the prompt kind, stores
every model's result and lists it back; OpenRouter itself is stubbed."""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.deps import require_admin, require_admin_account
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models.account import Account
from app.models.model_lab import ModelLabRun
from app.models.strategy import PromptTemplate
from app.services import model_lab

pytestmark = pytest.mark.pg_integration


def test_run_round_trip(monkeypatch) -> None:
    db = SessionLocal()
    admin = Account(email=f"lab-{uuid4().hex[:8]}@example.com", is_admin=True)
    db.add(admin)
    kind = db.execute(PromptTemplate.__table__.select().limit(1)).first()
    db.commit()
    seen = {}

    async def fake_run(models, system, user_input, **kw):
        seen["system"] = system
        return [{"model": m, "output": f"out {m}", "error": None, "cost_usd": 0.01} for m in models]

    monkeypatch.setattr(settings, "openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(model_lab, "run", fake_run)
    app.dependency_overrides[require_admin] = lambda: admin.id
    app.dependency_overrides[require_admin_account] = lambda: admin
    try:
        c = TestClient(app)
        assert c.get("/api/admin/model-lab/status").json()["configured"] is True
        body = {"models": ["a/one", "b/two"], "user_input": "test CV text"}
        if kind is not None:
            body["prompt_kind"] = kind.kind
        else:
            body["system_prompt"] = "You are a test."
        r = c.post("/api/admin/model-lab/runs", json=body)
        assert r.status_code == 200, r.text
        run = r.json()
        assert [x["model"] for x in run["results"]] == ["a/one", "b/two"]
        assert seen["system"] == (kind.content if kind is not None else "You are a test.")
        assert any(x["id"] == run["id"] for x in c.get("/api/admin/model-lab/runs").json())
        assert c.post("/api/admin/model-lab/runs",
                      json={"models": ["a", "a"], "user_input": "x",
                            "system_prompt": "s"}).status_code == 422
        assert c.delete(f"/api/admin/model-lab/runs/{run['id']}").status_code == 204
    finally:
        app.dependency_overrides.pop(require_admin, None)
        app.dependency_overrides.pop(require_admin_account, None)
        db.query(ModelLabRun).filter(ModelLabRun.created_by == admin.id).delete()
        db.delete(db.get(Account, admin.id))
        db.commit()
        db.close()
