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


def test_batch_runs_cases_records_checks_and_picks(monkeypatch) -> None:
    """A batch runs every selected case through each model (OpenRouter stubbed),
    stores per-model checks, summarises per model, records the admin's pick,
    and lists only single runs under /runs."""
    import asyncio

    from app.models.model_lab import ModelLabBatch
    from app.services import model_lab_suite

    db = SessionLocal()
    admin = Account(email=f"lab-{uuid4().hex[:8]}@example.com", is_admin=True)
    db.add(admin)
    db.commit()
    calls: list[tuple[str, int]] = []

    async def fake_run_messages(client, models, messages, *, max_tokens, temperature=None):
        calls.append((messages[0]["role"], max_tokens))
        return [
            {
                "model": m,
                "output": '{"path": "optimizer", "rationale": "x"}' if m == "a/good" else "nope",
                "error": None,
                "latency_ms": 100,
                "cost_usd": 0.001,
            }
            for m in models
        ]

    started: list = []
    monkeypatch.setattr(settings, "openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(model_lab, "run_messages", fake_run_messages)
    monkeypatch.setattr(model_lab_suite, "start_batch", lambda bid: started.append(bid))
    app.dependency_overrides[require_admin] = lambda: admin.id
    app.dependency_overrides[require_admin_account] = lambda: admin
    batch_id = None
    try:
        c = TestClient(app)
        cases = c.get("/api/admin/model-lab/suites").json()["cases"]
        assert any(x["id"] == "intent-optimizer" for x in cases)
        r = c.post(
            "/api/admin/model-lab/batches",
            json={"models": ["a/good", "b/bad"], "case_ids": ["intent-optimizer"]},
        )
        assert r.status_code == 200, r.text
        batch_id = r.json()["id"]
        assert r.json()["status"] == "running" and r.json()["cases_total"] == 1
        assert len(started) == 1

        # Run the batch body directly (the route schedules it on the loop).
        asyncio.run(model_lab_suite._run_batch(started[0]))
        assert calls == [("system", 200)]

        d = c.get(f"/api/admin/model-lab/batches/{batch_id}").json()
        assert d["status"] == "done" and d["cases_done"] == 1
        case = d["cases"][0]
        assert case["case_id"] == "intent-optimizer" and case["title"]
        good, bad = case["results"]
        assert all(ch["ok"] for ch in good["checks"])
        assert not any(ch["ok"] for ch in bad["checks"])
        per = {m["model"]: m for m in d["per_model"]}
        assert per["a/good"]["cases_all_passed"] == 1 and per["b/bad"]["cases_all_passed"] == 0
        assert per["a/good"]["cost_usd"] == pytest.approx(0.001)

        url = f"/api/admin/model-lab/batches/{batch_id}/cases/{case['run_id']}/preferred"
        assert c.put(url, json={"model": "b/bad"}).status_code == 204
        assert c.put(url, json={"model": "not/in/case"}).status_code == 422
        d = c.get(f"/api/admin/model-lab/batches/{batch_id}").json()
        assert d["cases"][0]["preferred_model"] == "b/bad"
        assert {m["model"]: m["preferred"] for m in d["per_model"]} == {"a/good": 0, "b/bad": 1}

        assert all(x["id"] != case["run_id"] for x in c.get("/api/admin/model-lab/runs").json())
        assert c.post(f"/api/admin/model-lab/batches/{batch_id}/resume").status_code == 409
        assert c.post("/api/admin/model-lab/batches",
                      json={"models": ["a"], "case_ids": ["nope"]}).status_code == 422
        assert c.delete(f"/api/admin/model-lab/batches/{batch_id}").status_code == 204
        batch_id = None
    finally:
        app.dependency_overrides.pop(require_admin, None)
        app.dependency_overrides.pop(require_admin_account, None)
        if batch_id:
            db.query(ModelLabRun).filter(ModelLabRun.batch_id == batch_id).delete()
            db.query(ModelLabBatch).filter(ModelLabBatch.id == batch_id).delete()
        db.delete(db.get(Account, admin.id))
        db.commit()
        db.close()
