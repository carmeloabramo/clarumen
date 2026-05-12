from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import LLMError, _extract_json, _prompt, call

_THINKING_BUDGET = 2_000


def split_cv_into_variants(db: Session, profile_id: UUID, raw_cv_text: str) -> list[dict[str, str]]:
    system = [{"type": "text", "text": _prompt(db, "cv_splitter")}]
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
