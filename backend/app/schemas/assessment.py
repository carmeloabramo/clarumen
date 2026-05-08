"""Pydantic schemas for assessment validation."""

from typing import Literal

from pydantic import BaseModel, Field, ValidationError

Strength = Literal["strong", "moderate", "weak"]
Severity = Literal["blocker", "soft", "nice_to_have"]
Tier = Literal["A", "B", "C"]
CVVariant = Literal["transformation", "systems", "product"]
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
    recommended_cv_variant: CVVariant
    apply_recommendation: ApplyRec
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
    lines.append(f"**Recommendation:** {a.overall.apply_recommendation.upper()}")
    lines.append(f"**CV variant:** {a.overall.recommended_cv_variant}")
    lines.append(f"**Energy alignment:** {a.energy_alignment}")
    lines.append("")
    lines.append(a.overall.rationale)
    lines.append("")
    if a.matches:
        lines.append("## Matches")
        for m in a.matches:
            lines.append(f"- **[{m.strength.upper()}]** {m.requirement}")
            for e in m.evidence:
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
