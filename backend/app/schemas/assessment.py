"""Pydantic schemas for assessment validation."""

from typing import Literal

from pydantic import BaseModel, Field, ValidationError

Strength = Literal["strong", "moderate", "weak"]
Severity = Literal["blocker", "soft", "nice_to_have"]
Tier = Literal["A", "B", "C"]
CVSlot = Literal["slot_1", "slot_2", "slot_3"]
ApplyRec = Literal["apply", "skip", "stretch"]
Energy = Literal["high", "medium", "low"]


class Evidence(BaseModel):
    source: str
    quote: str = ""
    talking_point: str


class Match(BaseModel):
    requirement: str
    strength: Strength
    evidence: list[Evidence] = []


class Gap(BaseModel):
    requirement: str
    severity: Severity
    what_is_missing: str
    mitigation: str


class Overall(BaseModel):
    fit_score: int = Field(ge=1, le=10)
    tier: Tier
    recommended_cv_slot: CVSlot | None = None
    apply_recommendation: ApplyRec
    # One-line BLUF verdict shown beside the score (assessor v4+). Default
    # empty so assessments persisted before v4 still validate, and a model
    # that omits it doesn't fail validation / trigger a retry.
    headline: str = ""
    rationale: str


class Assessment(BaseModel):
    overall: Overall
    matches: list[Match] = []
    gaps: list[Gap] = []
    hidden_signals: list[str] = []
    energy_alignment: Energy


def render_markdown(a: Assessment) -> str:
    lines: list[str] = []
    lines.append(f"# Assessment: {a.overall.fit_score}/10 — Tier {a.overall.tier}")
    if a.overall.headline:
        lines.append(f"_{a.overall.headline}_")
    lines.append(f"**Recommendation:** {a.overall.apply_recommendation.upper()}")
    lines.append(f"**CV slot:** {a.overall.recommended_cv_slot or 'none available'}")
    lines.append(f"**Energy alignment:** {a.energy_alignment}")
    lines.append("")
    lines.append(a.overall.rationale)
    lines.append("")
    if a.matches:
        lines.append("## Matches")
        for m in a.matches:
            lines.append(f"- **[{m.strength.upper()}]** {m.requirement}")
            for e in m.evidence:
                if e.quote:
                    lines.append(f'  - > "{e.quote}"')
                lines.append(f"  - {e.talking_point}  *(source: {e.source})*")
    if a.gaps:
        lines.append("\n## Gaps")
        for g in a.gaps:
            lines.append(f"- **[{g.severity.upper()}]** {g.requirement}")
            lines.append(f"  - Missing: {g.what_is_missing}")
            lines.append(f"  - Mitigation: {g.mitigation}")
    if a.hidden_signals:
        lines.append("\n## Hidden signals")
        for s in a.hidden_signals:
            lines.append(f"- {s}")
    return "\n".join(lines)


__all__ = ["Assessment", "ValidationError", "render_markdown"]
