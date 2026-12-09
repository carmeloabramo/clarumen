"""Size class per prompt kind, and model presets per maker.

Model lab "compare makers" batches run each case on the maker's model of the
case's class, so every maker is judged at the size the task needs instead of
every model on every prompt (decided with the owner, 2026-12-06).

The class is a judgement from what each prompt does, not a measurement:
- small: classify or extract, with a clear right answer;
- medium: write to a format (CVs, letters, interview material);
- large: judgement and conversation, the core product.
A batch can move a kind to another class (`class_overrides`); if a whole
class fails a prompt, it moves up one.

`coach_*_addendum` kinds are not separate calls (they are appended to the
coach system prompt), so they have no class.
"""
from __future__ import annotations

from typing import Literal

SizeClass = Literal["small", "medium", "large"]
SIZE_CLASSES: tuple[SizeClass, ...] = ("small", "medium", "large")

PROMPT_CLASS: dict[str, SizeClass] = {
    # Small: classify / extract.
    "safety_distress": "small",
    "topic_classifier": "small",
    "intent_classifier": "small",
    "normalize_ad": "small",
    "enrich_clean": "small",
    "achievements_extract": "small",
    "career_base_extract": "small",
    "linkedin_extract": "small",
    "cv_provenance": "small",
    "role_summary_restructurer": "small",
    "coach_commitment_extract": "small",
    "coach_memory_compact_ops": "small",
    "coach_session_wrapup": "small",
    "cv_splitter": "small",
    "profile_consolidate": "small",
    # Runs on Sonnet today: may need medium (tentative; the tests decide).
    "coach_extractor": "small",
    # Medium: write to a format.
    "tailoring": "medium",
    "cover_letter": "medium",
    "cv_composer": "medium",
    "interview_prep": "medium",
    "interview_mock_questions": "medium",
    "interview_mock_feedback": "medium",
    "linkedin": "medium",
    "career_brief_compose": "medium",
    # Judges which of two facts is out of date: pinned to Sonnet 5.5 (0286).
    "memory_review": "medium",
    # Large: judgement and conversation.
    "assessment": "large",
    "coach_system": "large",
    "coach_synthesis": "large",
    "coach_negotiation_synthesis": "large",
    "coach_offer_decision_synthesis": "large",
    "coach_promotion_synthesis": "large",
    "coach_role_fit_synthesis": "large",
}

# Editable starting points in the UI. OpenRouter ids from the EU catalogue
# (checked 2026-12-06). "Before 0272" is what production ran on Bedrock until
# 2026-12-07; production now runs the "Anthropic" lane's small and medium
# models (Sonnet 5.5 also for large; see 0272 for per-kind exceptions).
MAKER_PRESETS: list[dict[str, str]] = [
    {
        "label": "Before 0272",
        "small": "anthropic/claude-haiku-4.5",
        "medium": "anthropic/claude-sonnet-4.6",
        "large": "anthropic/claude-opus-4.6",
    },
    {
        "label": "Anthropic",
        "small": "anthropic/claude-haiku-5.5",
        "medium": "anthropic/claude-sonnet-5.5",
        "large": "anthropic/claude-opus-5.5",
    },
    {
        "label": "Mistral",
        "small": "mistralai/mistral-small-2603",
        "medium": "mistralai/mistral-large-4-0",
        "large": "mistralai/mistral-large-4-0",
    },
    {
        "label": "OpenAI",
        "small": "openai/gpt-6-luna",
        "medium": "openai/gpt-6.1-terra",
        "large": "openai/gpt-6.2-sol",
    },
    {
        "label": "Google",
        "small": "google/gemini-3.5-flash-lite",
        "medium": "google/gemini-4-hydrogen",
        "large": "google/gemini-4-carbon",
    },
]


def class_for(kind: str | None, overrides: dict[str, str] | None = None) -> SizeClass:
    """The class a kind runs at: the batch override, else the table, else
    medium (a kind added later without a class gets the middle size, never
    silently the smallest)."""
    if kind and overrides and overrides.get(kind) in SIZE_CLASSES:
        return overrides[kind]  # type: ignore[return-value]
    return PROMPT_CLASS.get(kind or "", "medium")
