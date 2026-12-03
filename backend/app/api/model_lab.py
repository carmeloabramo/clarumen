"""Admin Model lab routes — compare models on the same prompt via OpenRouter.

Thin shell over `services/model_lab.py`. Admin-only. Test inputs only: see the
service docstring for why this never touches user data or `agents.call()`.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_admin_account
from app.db import get_db
from app.models.account import Account
from app.models.model_lab import ModelLabRun
from app.models.strategy import PromptTemplate
from app.services import model_lab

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
    if row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    db.delete(row)
    db.commit()
