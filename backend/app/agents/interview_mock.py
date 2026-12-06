"""Mock-interview agent — text-only MVP (Bucket A A18).

Two prompt kinds, both routed through `call()` for budget + usage:

- ``interview_mock_questions`` — given a JD + the user's strongest master
  CV slot context, generate 3 STAR-suitable questions. Output: bare JSON
  ``{"questions": [str, str, str]}``.
- ``interview_mock_feedback`` — given the question + user's answer + JD,
  generate per-answer feedback. Output: bare JSON
  ``{"star_completeness": str, "recruiter_readback": str, "gaps": [str],
    "narrative": str, "score": int 1-5}``.

Language: questions follow the job ad's language (the prompt says so; no
interface-language directive, which would contradict it). Feedback follows
the interface language, except ``narrative``, which stays in the language
the candidate answered in.

Both pasted blobs (JD body, user answer) wrap with ``_wrap_pasted`` so
the prompt-injection envelope from the data-handling anchor applies.

Model: Sonnet 4.6 (pinned via the prompt_templates.model column on the
seed row — see migration 0098). Opus is overkill for STAR feedback;
Haiku risks under-calibrated scoring. Sonnet at ~€0.08 per full
3-question session is the right cost / quality point.
"""
from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    LLMError,
    _account_interface_language,
    _language_directive,
    _strategy_context,
    _wrap_pasted,
    call_json,
    get_prompt,
)

log = logging.getLogger(__name__)

# Default to 3 questions per session. Schema CHECK allows up to 10 if a
# future product change wants longer flows.
_QUESTIONS_PER_SESSION = 3
FEEDBACK_MAX_TOKENS = 1200

# Feedback fields that stay in the language the candidate answered in, not the
# interface language. Shared with the Model lab case builder.
MOCK_FEEDBACK_VERBATIM = [
    "`narrative`, which stays in the language of the candidate's answer",
]


def generate_questions(
    db: Session,
    account_id: UUID,
    jd_text: str,
    candidate_summary: str,
) -> list[str]:
    """Return ``_QUESTIONS_PER_SESSION`` STAR-suitable interview questions
    for the JD + candidate context. Raises ``LLMError`` on empty or
    unparseable output.
    """
    system = [
        {"type": "text", "text": get_prompt(db, "interview_mock_questions")},
        {
            "type": "text",
            "text": _strategy_context(db, account_id),
            "cache_control": {"type": "ephemeral"},
        },
    ]
    user_block = (
        "## Job description\n\n"
        f"{_wrap_pasted('job_description', jd_text)}\n\n"
        "## Candidate context\n\n"
        f"{_wrap_pasted('candidate_summary', candidate_summary)}\n\n"
        f"Generate exactly {_QUESTIONS_PER_SESSION} STAR-suitable interview "
        "questions. Output JSON only."
    )
    # call_json retries once on unparseable JSON (a dropped closing brace
    # was seen on Sonnet 5.5 in the Model lab, 2026-12-06).
    parsed = call_json(
        "interview_mock_questions",
        db,
        account_id,
        system_blocks=system,
        user_text=user_block,
        max_tokens=600,
        prompt_kind="interview_mock_questions",
    )
    if not isinstance(parsed, dict):
        raise LLMError(f"Mock-interview questions: expected dict, got {type(parsed).__name__}")
    questions = parsed.get("questions")
    if not isinstance(questions, list) or len(questions) < 1:
        raise LLMError("Mock-interview questions: missing or empty 'questions' array")
    # Trim to the expected count. The model is expected to emit exactly
    # _QUESTIONS_PER_SESSION questions; under-emit raises rather than
    # duplicating, since a candidate seeing the same question twice is
    # worse than a clean 502 that the API layer already handles.
    questions = [str(q).strip() for q in questions if str(q).strip()]
    if not questions:
        raise LLMError("Mock-interview questions: all questions empty after trim")
    if len(questions) < _QUESTIONS_PER_SESSION:
        raise LLMError(
            f"Mock-interview questions: expected {_QUESTIONS_PER_SESSION}, "
            f"got {len(questions)} — refusing to duplicate questions"
        )
    return questions[:_QUESTIONS_PER_SESSION]


def generate_feedback(
    db: Session,
    account_id: UUID,
    jd_text: str,
    question: str,
    answer: str,
) -> dict:
    """Return per-answer feedback dict with keys ``star_completeness``,
    ``recruiter_readback``, ``gaps``, ``narrative``, ``score``.
    """
    system: list[dict] = [
        {"type": "text", "text": get_prompt(db, "interview_mock_feedback")},
        {
            "type": "text",
            "text": _strategy_context(db, account_id),
            "cache_control": {"type": "ephemeral"},
        },
    ]
    directive = _language_directive(
        _account_interface_language(db, account_id),
        keep_original=MOCK_FEEDBACK_VERBATIM,
    )
    if directive:
        system.append({"type": "text", "text": directive})
    user_block = (
        "## Job description\n\n"
        f"{_wrap_pasted('job_description', jd_text)}\n\n"
        f"## Question\n\n{question}\n\n"
        "## Candidate answer\n\n"
        f"{_wrap_pasted('candidate_answer', answer)}\n\n"
        "Score the answer and return JSON only."
    )
    # 1200, was 700: Sonnet 5.5 writes fuller feedback and was cut off at 700
    # in the Model lab (2026-12-06). A cut reply is not retried by call_json.
    parsed = call_json(
        "interview_mock_feedback",
        db,
        account_id,
        system_blocks=system,
        user_text=user_block,
        max_tokens=FEEDBACK_MAX_TOKENS,
        prompt_kind="interview_mock_feedback",
    )
    if not isinstance(parsed, dict):
        raise LLMError(f"Mock-interview feedback: expected dict, got {type(parsed).__name__}")
    # Normalise + clamp the score to the 1-5 contract.
    score_raw = parsed.get("score")
    try:
        score = int(score_raw) if score_raw is not None else None
    except (TypeError, ValueError):
        score = None
    if score is not None and not (1 <= score <= 5):
        log.warning("interview_mock_feedback: score %r out of range; clamping", score_raw)
        score = max(1, min(5, score))
    parsed["score"] = score
    return parsed
