from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import _extract_json, call, get_prompt


def normalize_ad(db: Session, account_id: UUID, raw_text: str) -> dict:
    prompt = get_prompt(db, "normalize_ad")
    system = [{"type": "text", "text": prompt}]
    out = call("normalizer", db, account_id, system_blocks=system, user_text=raw_text, max_tokens=2000, prompt_kind="normalize_ad")
    return _extract_json(out)
