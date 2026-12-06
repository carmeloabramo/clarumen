"""Admin Model lab routes — compare models on the same prompt via OpenRouter.

Thin shell over `services/model_lab.py`. Admin-only. Test inputs only: see the
service docstring for why this never touches user data or `agents.call()`.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_admin_account
from app.db import get_db
from app.models.account import Account
from app.models.model_lab import ModelLabBatch, ModelLabRun
from app.models.strategy import PromptTemplate
from app.services import model_lab, model_lab_suite
from app.services.model_classes import MAKER_PRESETS, PROMPT_CLASS, SIZE_CLASSES

router = APIRouter(prefix="/admin/model-lab", tags=["admin"])


class LabStatus(BaseModel):
    configured: bool
    max_models: int
    prompt_kinds: list[str]


class LabRunIn(BaseModel):
    models: list[str] = Field(min_length=1, max_length=model_lab.MAX_MODELS)
    # Either a prompt_templates kind (its current content is used) or a pasted
    # system prompt. A pasted one wins when both are sent.
    prompt_kind: str | None = Field(default=None, max_length=64)
    system_prompt: str | None = Field(default=None, max_length=100_000)
    user_input: str = Field(min_length=1, max_length=100_000)
    max_tokens: int = Field(default=2000, ge=16, le=16_000)
    temperature: float | None = Field(default=None, ge=0, le=2)

    @field_validator("models")
    @classmethod
    def _distinct(cls, v: list[str]) -> list[str]:
        cleaned = [m.strip() for m in v if m.strip()]
        if len(set(cleaned)) != len(cleaned) or not cleaned:
            raise ValueError("pick 1 to 3 different models")
        return cleaned


class LabRunOut(BaseModel):
    id: UUID
    prompt_kind: str | None
    system_prompt: str
    user_input: str
    results: list[dict[str, Any]]
    created_at: datetime


def _out(r: ModelLabRun) -> LabRunOut:
    return LabRunOut(
        id=r.id,
        prompt_kind=r.prompt_kind,
        system_prompt=r.system_prompt,
        user_input=r.user_input,
        results=r.results,
        created_at=r.created_at,
    )


@router.get("/status", response_model=LabStatus)
def status(_: UUID = Depends(require_admin), db: Session = Depends(get_db)) -> LabStatus:
    kinds = db.execute(select(PromptTemplate.kind).order_by(PromptTemplate.kind)).scalars().all()
    return LabStatus(
        configured=model_lab.configured(),
        max_models=model_lab.MAX_MODELS,
        prompt_kinds=list(kinds),
    )


@router.get("/models")
async def models(_: UUID = Depends(require_admin)) -> list[dict[str, Any]]:
    try:
        return await model_lab.list_models()
    except model_lab.LabNotConfigured as e:
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not set.") from e
    except Exception as e:  # network / upstream
        raise HTTPException(status_code=502, detail="Could not load models from OpenRouter.") from e


@router.post("/runs", response_model=LabRunOut)
async def create_run(
    body: LabRunIn,
    admin: Account = Depends(require_admin_account),
    db: Session = Depends(get_db),
) -> LabRunOut:
    system = (body.system_prompt or "").strip()
    kind = body.prompt_kind
    if not system:
        if not kind:
            raise HTTPException(status_code=422, detail="Pick a prompt or paste a system prompt.")
        row = db.execute(
            select(PromptTemplate).where(PromptTemplate.kind == kind)
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Unknown prompt {kind!r}.")
        system = row.content
    try:
        results = await model_lab.run(
            body.models,
            system,
            body.user_input,
            max_tokens=body.max_tokens,
            temperature=body.temperature,
        )
    except model_lab.LabNotConfigured as e:
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not set.") from e
    run = ModelLabRun(
        created_by=admin.id,
        prompt_kind=kind,
        system_prompt=system,
        user_input=body.user_input,
        results=results,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return _out(run)


@router.get("/runs", response_model=list[LabRunOut])
def list_runs(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db), limit: int = 20
) -> list[LabRunOut]:
    rows = (
        db.execute(
            select(ModelLabRun)
            .where(ModelLabRun.batch_id.is_(None))
            .order_by(ModelLabRun.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
        .scalars()
        .all()
    )
    return [_out(r) for r in rows]


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(
    run_id: UUID, _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> None:
    row = db.get(ModelLabRun, run_id)
    if row is None or row.batch_id is not None:
        raise HTTPException(status_code=404, detail="Run not found")
    db.delete(row)
    db.commit()


# --------------------------------------------------------------------------
# Test suites: built-in made-up cases run as a batch (services/model_lab_suite)
# --------------------------------------------------------------------------


def _suite() -> model_lab_suite.Suite:
    try:
        return model_lab_suite.load_suite()
    except model_lab_suite.SuiteError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/suites")
def suites(_: UUID = Depends(require_admin)) -> dict[str, Any]:
    s = _suite()
    return {
        "personas": [
            {"id": p.id, "label": p.label, "stress": p.stress} for p in s.personas.values()
        ],
        "jobs": [{"id": j.id, "label": j.label, "stress": j.stress} for j in s.jobs.values()],
        # "Compare makers": each kind's size class and the editable presets.
        "classes": PROMPT_CLASS,
        "presets": MAKER_PRESETS,
        "max_lanes": model_lab.MAX_LANES,
        "cases": [
            {
                "id": c.id,
                "kind": c.kind,
                "title": c.title,
                "stress": c.stress,
                "persona": c.persona,
                "job": c.job,
                "checks": [model_lab_suite._label(k) for k in c.checks],
            }
            for c in s.cases
        ],
    }


@router.get("/suites/cases/{case_id}/preview")
def preview_case(
    case_id: str, _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Exactly what a batch would send for this case, with the prompt as it
    is in Admin -> Prompts right now."""
    s = _suite()
    case = s.case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Unknown case")
    try:
        built = model_lab_suite.build_case(db, case, s)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Could not build case: {e}") from e
    return {"system": built.system, "messages": built.messages, "max_tokens": built.max_tokens}


class LaneIn(BaseModel):
    """One maker in a "compare makers" batch: its model per size class."""

    label: str = Field(min_length=1, max_length=40)
    small: str = Field(min_length=3, max_length=200)
    medium: str = Field(min_length=3, max_length=200)
    large: str = Field(min_length=3, max_length=200)

    @field_validator("label", "small", "medium", "large", mode="before")
    @classmethod
    def _strip(cls, v: object) -> object:
        # Before the length checks, so "   " is rejected rather than stored
        # as an empty label (results are keyed by it).
        return v.strip() if isinstance(v, str) else v

    @field_validator("small", "medium", "large")
    @classmethod
    def _slug(cls, v: str) -> str:
        from app.agents import is_openrouter_slug

        if not is_openrouter_slug(v):
            raise ValueError("use an OpenRouter id, vendor/model")
        return v


class BatchIn(BaseModel):
    # Exactly one of `models` (compare models) or `lanes` (compare makers).
    models: list[str] = Field(default_factory=list, max_length=model_lab.MAX_MODELS)
    lanes: list[LaneIn] = Field(default_factory=list, max_length=model_lab.MAX_LANES)
    # {prompt_kind: small|medium|large}, this batch only (makers batches).
    class_overrides: dict[str, str] = Field(default_factory=dict, max_length=100)
    # Empty = every case in the suite.
    case_ids: list[str] = Field(default_factory=list, max_length=500)
    temperature: float | None = Field(default=None, ge=0, le=2)

    @field_validator("models")
    @classmethod
    def _distinct(cls, v: list[str]) -> list[str]:
        return LabRunIn._distinct(v) if v else v

    @field_validator("class_overrides")
    @classmethod
    def _classes(cls, v: dict[str, str]) -> dict[str, str]:
        bad = {k: c for k, c in v.items() if c not in SIZE_CLASSES}
        if bad:
            raise ValueError(f"class must be one of {', '.join(SIZE_CLASSES)}")
        unknown = sorted(set(v) - PROMPT_CLASS.keys())
        if unknown:
            # A typo would otherwise be ignored silently by class_for().
            raise ValueError(f"unknown prompt kinds: {', '.join(unknown)}")
        return v

    @model_validator(mode="after")
    def _one_mode(self) -> BatchIn:
        if bool(self.models) == bool(self.lanes):
            raise ValueError("send either models or lanes")
        labels = [lane.label for lane in self.lanes]
        if len(set(labels)) != len(labels):
            raise ValueError("each maker needs its own label")
        return self


class ClassSummary(BaseModel):
    calls: int
    cost_usd: float
    avg_cost_usd: float | None
    avg_latency_ms: int | None


class ModelSummary(BaseModel):
    # The model id, or the lane label in a makers batch.
    model: str
    cost_usd: float
    avg_latency_ms: int | None
    max_latency_ms: int | None
    checks_passed: int
    checks_total: int
    cases_all_passed: int
    errors: int
    preferred: int
    # Makers batches: the same numbers per size class (empty otherwise).
    per_class: dict[str, ClassSummary] = Field(default_factory=dict)


class BatchSummary(BaseModel):
    id: UUID
    models: list[str]
    lanes: list[dict[str, str]] | None = None
    class_overrides: dict[str, str] | None = None
    status: str
    created_at: datetime
    finished_at: datetime | None
    cases_total: int
    cases_done: int
    preferred_total: int
    per_model: list[ModelSummary]


class BatchCase(BaseModel):
    run_id: UUID
    case_id: str
    prompt_kind: str | None
    title: str | None
    stress: str | None
    system_prompt: str
    user_input: str
    results: list[dict[str, Any]]
    preferred_model: str | None


class BatchDetail(BatchSummary):
    cases: list[BatchCase]


def _class_summary(rows: list[dict[str, Any]]) -> ClassSummary:
    """Cost and speed of one lane's calls in one size class. Average cost is
    per call that reported a cost, so an errored call doesn't drag it down."""
    costs = [x["cost_usd"] for x in rows if x.get("cost_usd") is not None]
    lats = [x["latency_ms"] for x in rows if x.get("latency_ms") is not None and not x.get("error")]
    return ClassSummary(
        calls=len(rows),
        cost_usd=round(sum(costs), 6),
        avg_cost_usd=round(sum(costs) / len(costs), 6) if costs else None,
        avg_latency_ms=int(sum(lats) / len(lats)) if lats else None,
    )


def _summarise(b: ModelLabBatch, runs: list[ModelLabRun]) -> BatchSummary:
    per: list[ModelSummary] = []
    for m in b.models:
        cost, lats, passed, total, all_ok, errors = 0.0, [], 0, 0, 0, 0
        by_class: dict[str, list[dict[str, Any]]] = {}
        for r in runs:
            res = next((x for x in r.results if x.get("model") == m), None)
            if res is None:
                continue
            if res.get("size_class"):
                by_class.setdefault(res["size_class"], []).append(res)
            cost += res.get("cost_usd") or 0.0
            if res.get("latency_ms") is not None:
                lats.append(res["latency_ms"])
            if res.get("error"):
                errors += 1
            checks = res.get("checks") or []
            ok = sum(1 for c in checks if c.get("ok"))
            passed += ok
            total += len(checks)
            if not res.get("error") and ok == len(checks):
                all_ok += 1
        per.append(
            ModelSummary(
                model=m,
                cost_usd=round(cost, 6),
                avg_latency_ms=int(sum(lats) / len(lats)) if lats else None,
                max_latency_ms=max(lats) if lats else None,
                checks_passed=passed,
                checks_total=total,
                cases_all_passed=all_ok,
                errors=errors,
                preferred=sum(1 for r in runs if r.preferred_model == m),
                per_class={c: _class_summary(rows) for c, rows in by_class.items()},
            )
        )
    return BatchSummary(
        id=b.id,
        models=list(b.models),
        lanes=b.lanes,
        class_overrides=b.class_overrides,
        status=model_lab_suite.effective_status(b.status, b.updated_at),
        created_at=b.created_at,
        finished_at=b.finished_at,
        cases_total=len(b.case_ids),
        cases_done=len(runs),
        preferred_total=sum(1 for r in runs if r.preferred_model),
        per_model=per,
    )


def _batch_runs(db: Session, batch_id: UUID) -> list[ModelLabRun]:
    return list(
        db.execute(select(ModelLabRun).where(ModelLabRun.batch_id == batch_id)).scalars().all()
    )


@router.post("/batches", response_model=BatchSummary)
async def create_batch(
    body: BatchIn,
    admin: Account = Depends(require_admin_account),
    db: Session = Depends(get_db),
) -> BatchSummary:
    if not model_lab.configured():
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not set.")
    s = _suite()
    known = [c.id for c in s.cases]
    case_ids = [c for c in known if c in set(body.case_ids)] if body.case_ids else known
    unknown = set(body.case_ids) - set(known)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown cases: {', '.join(sorted(unknown))}")
    if not case_ids:
        raise HTTPException(status_code=422, detail="Pick at least one case.")
    lanes = [lane.model_dump() for lane in body.lanes] or None
    batch = ModelLabBatch(
        created_by=admin.id,
        # A makers batch keys its results by lane label (see _summarise).
        models=[lane["label"] for lane in lanes] if lanes else body.models,
        lanes=lanes,
        class_overrides=(body.class_overrides or None) if lanes else None,
        case_ids=case_ids,
        temperature=body.temperature,
        status="running",
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    model_lab_suite.start_batch(batch.id)
    return _summarise(batch, [])


@router.get("/batches", response_model=list[BatchSummary])
def list_batches(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db), limit: int = 20
) -> list[BatchSummary]:
    batches = (
        db.execute(
            select(ModelLabBatch)
            .order_by(ModelLabBatch.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
        .scalars()
        .all()
    )
    return [_summarise(b, _batch_runs(db, b.id)) for b in batches]


@router.get("/batches/{batch_id}", response_model=BatchDetail)
def get_batch(
    batch_id: UUID, _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> BatchDetail:
    b = db.get(ModelLabBatch, batch_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    runs = _batch_runs(db, batch_id)
    try:
        s: model_lab_suite.Suite | None = model_lab_suite.load_suite()
    except model_lab_suite.SuiteError:
        s = None
    order = {cid: i for i, cid in enumerate(b.case_ids)}
    runs.sort(key=lambda r: order.get(r.case_id or "", len(order)))
    cases = []
    for r in runs:
        c = s.case(r.case_id or "") if s else None
        cases.append(
            BatchCase(
                run_id=r.id,
                case_id=r.case_id or "",
                prompt_kind=r.prompt_kind,
                title=c.title if c else None,
                stress=c.stress if c else None,
                system_prompt=r.system_prompt,
                user_input=r.user_input,
                results=r.results,
                preferred_model=r.preferred_model,
            )
        )
    return BatchDetail(**_summarise(b, runs).model_dump(), cases=cases)


@router.post("/batches/{batch_id}/resume", response_model=BatchSummary)
async def resume_batch(
    batch_id: UUID, _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> BatchSummary:
    """Run the cases an interrupted batch never finished."""
    b = db.get(ModelLabBatch, batch_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    if model_lab_suite.effective_status(b.status, b.updated_at) != "interrupted":
        raise HTTPException(status_code=409, detail="Only an interrupted batch can be resumed.")
    if not model_lab.configured():
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not set.")
    b.status = "running"
    b.updated_at = datetime.now(UTC)
    b.finished_at = None
    db.commit()
    model_lab_suite.start_batch(b.id)
    return _summarise(b, _batch_runs(db, b.id))


class PreferredIn(BaseModel):
    model: str | None = Field(default=None, max_length=200)


@router.put("/batches/{batch_id}/cases/{run_id}/preferred", status_code=204)
def set_preferred(
    batch_id: UUID,
    run_id: UUID,
    body: PreferredIn,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    """Record (or clear, with null) which model gave the best answer."""
    r = db.get(ModelLabRun, run_id)
    if r is None or r.batch_id != batch_id:
        raise HTTPException(status_code=404, detail="Case result not found")
    if body.model is not None and body.model not in {x.get("model") for x in r.results}:
        raise HTTPException(status_code=422, detail="That model is not part of this case.")
    r.preferred_model = body.model
    db.commit()


@router.delete("/batches/{batch_id}", status_code=204)
def delete_batch(
    batch_id: UUID, _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> None:
    b = db.get(ModelLabBatch, batch_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    # Explicit child delete: the FK cascades in Postgres, but SQLite tests
    # don't enforce FKs.
    db.execute(delete(ModelLabRun).where(ModelLabRun.batch_id == batch_id))
    db.delete(b)
    db.commit()
