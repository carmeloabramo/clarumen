from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import LLMError, _extract_json, call

INTENT_CLASSIFIER_SYSTEM = """You are classifying a career professional's situation based on a short statement they wrote.

Optimizer: someone who knows their direction and target. They want better execution — a sharper CV, stronger positioning, a tailored application. They are not lost; they need tools.

Searcher: someone who is unclear on direction. They feel stuck, burned out, or unfulfilled. They have not found work they want to move towards. They need to think before they execute.

Respond ONLY with a JSON object in this exact shape:
{"path": "optimizer"|"searcher"|"unclear", "rationale": "one sentence explaining your classification"}

Rules:
- "unclear" only when the statement is too vague, short, or off-topic to classify with confidence.
- Do not explain your reasoning outside the JSON object.
- Do not add code fences."""


def classify_intent(db: Session, account_id: UUID, answer: str) -> dict:
    system = [{"type": "text", "text": INTENT_CLASSIFIER_SYSTEM}]
    try:
        out = call("classifier", db, account_id, system_blocks=system, user_text=answer.strip(), max_tokens=200)
        data = _extract_json(out)
        path = data.get("path", "unclear")
        if path not in ("optimizer", "searcher", "unclear"):
            path = "unclear"
        return {"path": path, "rationale": str(data.get("rationale", ""))}
    except LLMError:
        return {"path": "unclear", "rationale": ""}
