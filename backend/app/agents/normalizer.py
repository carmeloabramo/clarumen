from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import LLMError, _extract_json, _prompt, call


def normalize_ad(db: Session, profile_id: UUID, raw_text: str) -> dict:
    prompt = _prompt(db, "normalize_ad")
    system = [{"type": "text", "text": prompt}]
    out = call("normalizer", db, profile_id, system_blocks=system, user_text=raw_text, max_tokens=2000)
    return _extract_json(out)
