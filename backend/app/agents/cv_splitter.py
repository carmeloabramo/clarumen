from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import LLMError, _extract_json, call

_THINKING_BUDGET = 2_000

_SYSTEM_PROMPT = (
    "You are restructuring a candidate's existing CV into up to 3 themed master variants. "
    "Each variant should re-emphasise different strengths suitable for a distinct role family "
    "(e.g. transformation leadership, systems & operations, technical product, etc. — pick "
    "what genuinely fits this candidate's history). "
    "Return ONLY a JSON object with shape: "
    '{"variants": [{"title": "...", "content_md": "..."}, ...]} '
    "with 1, 2, or 3 entries. "
    "Each title is a short label (4 words max). "
    "Each content_md is a complete Markdown CV optimised for that direction. "
    "Stay truthful — re-emphasise content, do not invent. "
    "Keep ATS-friendly structure (single column, real headings)."
)


def split_cv_into_variants(db: Session, profile_id: UUID, raw_cv_text: str) -> list[dict[str, str]]:
    system = [{"type": "text", "text": _SYSTEM_PROMPT}]
    out = call(
        "cv_splitter", db, profile_id,
        system_blocks=system,
        user_text=f"# Source CV\n\n{raw_cv_text}",
        max_tokens=12000,
        thinking_budget=_THINKING_BUDGET,
    )
    data = _extract_json(out)
    raw = data.get("variants", [])
    if not isinstance(raw, list):
        raise LLMError("Expected 'variants' to be a list")
    out_list: list[dict[str, str]] = []
    for v in raw[:3]:
        if not isinstance(v, dict):
            continue
        title = str(v.get("title", "")).strip()[:200]
        content = str(v.get("content_md", "")).strip()
        if content:
            out_list.append({"title": title or "Variant", "content_md": content})
    if not out_list:
        raise LLMError("LLM returned no variants")
    return out_list
