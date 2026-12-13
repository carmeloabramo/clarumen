"""Hand-authored "where is this prompt used" registry for /admin/prompts.

Each prompt `kind` maps to where it runs: the `agent` literal it logs under
in `llm_usage` (the stats key — note the coach family all share `"coach"`),
the route/trigger that invokes it, the backend + frontend files, and a
one-line description. This is the metadata the admin Prompts "where used"
panel renders alongside live call stats (docs/05-agents.md, 2026-06-16 ADR).

Source of truth caveat: route/trigger/frontend are authored by hand and can
drift from code — `tests/integration/test_prompt_usage_pg.py` enforces that
every *seeded* kind has an entry (existence), not content accuracy. When you
add a new prompt kind, add its entry here in the same change.
"""
from __future__ import annotations

from dataclasses import dataclass

INTERNAL = "—"  # internal/background — no HTTP route or frontend surface


@dataclass(frozen=True)
class PromptUsageMeta:
    agent: str  # the llm_usage.agent literal this prompt logs under (stats key)
    route: str
    backend: str
    trigger: str
    frontend: str
    description: str
    user_facing: bool


PROMPT_USAGE: dict[str, PromptUsageMeta] = {
    # ── Job pipeline ──────────────────────────────────────────────────────
    "normalize_ad": PromptUsageMeta(
        agent="normalizer",
        route="POST /api/jobs",
        backend="app/agents/normalizer.py",
        trigger="Adding or pasting a job",
        frontend="components/AddJobModal.tsx",
        description="Normalises a raw job ad into structured fields",
        user_facing=True,
    ),
    "cv_provenance": PromptUsageMeta(
        agent="cv_provenance",
        route="POST /api/jobs/{id}/cv/provenance",
        backend="app/agents/cv_provenance.py",
        trigger="After tailoring / condensing a CV, or the Sources panel's Check sources",
        frontend="components/jobs/SourcesPanel.tsx · components/TailoringView.tsx",
        description="Verifies each tailored-CV bullet against the Career Base (claim provenance)",
        user_facing=True,
    ),
    "assessment": PromptUsageMeta(
        agent="assessor",
        route="POST /api/jobs/{id}/assess",
        backend="app/agents/assessor.py",
        trigger="Assess / refresh a job's fit",
        frontend="components/AssessmentView.tsx · pages/JobDetail.tsx",
        description="Scores job fit 1–10 via the structured rubric",
        user_facing=True,
    ),
    "tailoring": PromptUsageMeta(
        agent="tailoring",
        route="POST /api/jobs/{id}/tailor",
        backend="app/agents/tailoring.py",
        trigger="Tailor / condense the CV for a job",
        frontend="components/TailoringView.tsx",
        description="Rewrites the master CV targeted to one job",
        user_facing=True,
    ),
    "cover_letter": PromptUsageMeta(
        agent="cover_letter",
        route="POST /api/jobs/{id}/cover-letter",
        backend="app/agents/cover_letter.py",
        trigger="Generate a cover letter",
        frontend="pages/JobDetail.tsx",
        description="Drafts a cover letter matched to the job + CV",
        user_facing=True,
    ),
    "interview_prep": PromptUsageMeta(
        agent="interview",
        route="POST /api/jobs/{id}/interview-prep",
        backend="app/agents/interview.py",
        trigger="Interview prep notes for a job",
        frontend="components/InterviewPrepView.tsx",
        description="Prep notes: likely questions and angles",
        user_facing=True,
    ),
    # ── Career base / strategy ────────────────────────────────────────────
    "cv_splitter": PromptUsageMeta(
        agent="cv_splitter",
        route="POST /api/career-base/import",
        backend="app/agents/cv_splitter.py",
        trigger="Importing an existing CV",
        frontend="pages/CareerBase.tsx (Import tab)",
        description="Splits an uploaded CV into structured roles",
        user_facing=True,
    ),
    "cv_composer": PromptUsageMeta(
        agent="cv_composer",
        route="POST /api/strategy/master-cv/compose",
        backend="app/agents/cv_composer.py",
        trigger="Compose a master CV",
        frontend="pages/StrategyLibrary.tsx (Master CVs)",
        description="Composes a master CV from the career base",
        user_facing=True,
    ),
    "career_brief_compose": PromptUsageMeta(
        agent="career_brief",
        route="POST /api/strategy/brief/compose",
        backend="app/agents/career_brief.py",
        trigger="Compose the Career Direction Brief",
        frontend="pages/StrategyLibrary.tsx",
        description="Builds the 2-page career direction brief",
        user_facing=True,
    ),
    "linkedin": PromptUsageMeta(
        agent="linkedin",
        route="POST /api/strategy/linkedin/generate",
        backend="app/agents/linkedin.py",
        trigger="Generate LinkedIn copy",
        frontend="pages/StrategyLibrary.tsx (LinkedIn)",
        description="Generates LinkedIn headline / about / experience",
        user_facing=True,
    ),
    # ── Enrich / extraction (Career Base import) ──────────────────────────
    "enrich_clean": PromptUsageMeta(
        agent="enrich_clean",
        route="POST /api/career-base/enrich",
        backend="app/agents/enrich.py",
        trigger="Clean pasted resume text",
        frontend="pages/CareerBase.tsx (Enrich)",
        description="Cleans raw resume text before parsing",
        user_facing=True,
    ),
    "linkedin_extract": PromptUsageMeta(
        agent="linkedin_extract",
        route="POST /api/career-base/extract",
        backend="app/agents/enrich.py",
        trigger="Import from a LinkedIn export",
        frontend="pages/CareerBase.tsx (Import tab)",
        description="Extracts structure from a LinkedIn export",
        user_facing=True,
    ),
    "achievements_extract": PromptUsageMeta(
        agent="achievements_extract",
        route="POST /api/career-base/extract",
        backend="app/agents/enrich.py",
        trigger="Extract achievements from text",
        frontend="pages/CareerBase.tsx",
        description="Extracts achievements from pasted text",
        user_facing=True,
    ),
    "career_base_extract": PromptUsageMeta(
        agent="career_base_extract",
        route="POST /api/career-base/extract",
        backend="app/agents/enrich.py",
        trigger="Extract the career base from a CV",
        frontend="pages/CareerBase.tsx (Import tab)",
        description="Extracts the career base from imported text",
        user_facing=True,
    ),
    "role_summary_restructurer": PromptUsageMeta(
        agent="role_summary_restructurer",
        route=INTERNAL,
        backend="app/agents/role_summary_restructurer.py",
        trigger="Role summary reshape (migration backfill / role edit)",
        frontend=INTERNAL,
        description="Reshapes a free-text role summary into bullets",
        user_facing=False,
    ),
    # ── Coach (all share agent='coach' in llm_usage) ──────────────────────
    "coach_system": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/messages",
        backend="app/agents/coach.py",
        trigger="Any user message in an open coach session",
        frontend="pages/CareerCoach.tsx · components/CoachChat.tsx",
        description="The career coach's base system prompt",
        user_facing=True,
    ),
    "coach_career_base_addendum": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/messages",
        backend="app/agents/coach.py",
        trigger="Coach turn in the Career Base context",
        frontend="components/FloatingCoach.tsx",
        description="Career-base context addendum to the coach prompt",
        user_facing=True,
    ),
    "coach_offer_decision_addendum": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/messages",
        backend="app/agents/coach.py",
        trigger="Coach turn in the offer-decision context",
        frontend="pages/OfferDecisionView.tsx",
        description="Offer-decision addendum to the coach prompt",
        user_facing=True,
    ),
    "coach_playback_addendum": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/message",
        backend="app/agents/coach.py",
        trigger="Coach turn in the career coach while playback mode is on (Admin -> Settings)",
        frontend="pages/CareerCoach.tsx",
        description="Playback mode: the coach decides when to reflect back directions",
        user_facing=True,
    ),
    "coach_tidy_addendum": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/messages",
        backend="app/services/coach_tidy.py",
        trigger="Coach turn in the career coach while the session has open tidy-up cards",
        frontend="pages/CareerCoach.tsx",
        description="Tidy-up cards: duplicate jobs, stale notes, unanswered suggestions",
        user_facing=True,
    ),
    "coach_promotion_addendum": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/messages",
        backend="app/agents/coach.py",
        trigger="Coach turn in the promotion context",
        frontend="pages/PromotionCoachView.tsx",
        description="Promotion addendum to the coach prompt",
        user_facing=True,
    ),
    "coach_negotiation_addendum": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/messages",
        backend="app/agents/coach.py",
        trigger="Coach turn in the negotiation context",
        frontend="pages/NegotiationCoachView.tsx",
        description="Salary-negotiation addendum to the coach prompt",
        user_facing=True,
    ),
    "coach_role_fit_addendum": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/messages",
        backend="app/agents/coach.py",
        trigger="Coach turn in the role-fit context",
        frontend="pages/RoleFitView.tsx",
        description="Role-fit discernment addendum to the coach prompt",
        user_facing=True,
    ),
    "coach_synthesis": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/synthesize",
        backend="app/agents/coach.py",
        trigger="Synthesise a find-a-direction coach session",
        frontend="pages/CareerCoach.tsx",
        description="Turns a session into a direction synthesis",
        user_facing=True,
    ),
    "coach_offer_decision_synthesis": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/synthesize",
        backend="app/agents/coach.py",
        trigger="Synthesise an offer-decision session",
        frontend="pages/OfferDecisionView.tsx",
        description="Offer-decision synthesis",
        user_facing=True,
    ),
    "coach_promotion_synthesis": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/synthesize",
        backend="app/agents/coach.py",
        trigger="Synthesise a promotion session",
        frontend="pages/PromotionCoachView.tsx",
        description="Promotion synthesis",
        user_facing=True,
    ),
    "coach_negotiation_synthesis": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/synthesize",
        backend="app/agents/coach.py",
        trigger="Synthesise a negotiation session",
        frontend="pages/NegotiationCoachView.tsx",
        description="Salary-negotiation synthesis",
        user_facing=True,
    ),
    "coach_role_fit_synthesis": PromptUsageMeta(
        agent="coach",
        route="POST /api/coach/sessions/{id}/synthesize",
        backend="app/agents/coach.py",
        trigger="Synthesise a role-fit session",
        frontend="pages/RoleFitView.tsx",
        description="Role-fit recommendation synthesis",
        user_facing=True,
    ),
    "coach_commitment_extract": PromptUsageMeta(
        agent="coach_commitment_extract",
        route=INTERNAL,
        backend="app/agents/coach_commitment.py",
        trigger="Coach session closed (background)",
        frontend=INTERNAL,
        description="Extracts commitments from a closed session",
        user_facing=False,
    ),
    "coach_memory_compact_ops": PromptUsageMeta(
        agent="coach_memory_compact",
        route=INTERNAL,
        backend="app/agents/coach_memory.py",
        trigger="Coach memory compaction (background)",
        frontend=INTERNAL,
        description=(
            "Emits add/replace/remove operations over coach_memory_entries "
            "(migration 0193). Replaces the whole-digest rewrite."
        ),
        user_facing=False,
    ),
    "coach_session_wrapup": PromptUsageMeta(
        agent="coach_session_wrapup",
        route=INTERNAL,
        backend="app/agents/coach_wrapup.py",
        trigger="Coach session closed (close / save-to-library)",
        frontend=INTERNAL,
        description=(
            "Memory operations and the closing commitment in one call "
            "(migration 0229). Falls back to coach_commitment_extract."
        ),
        user_facing=False,
    ),
    "profile_consolidate": PromptUsageMeta(
        agent="profile_consolidate",
        route=INTERNAL,
        backend="app/agents/profile_consolidator.py",
        trigger="Nightly cron (app.cron.run_maintenance)",
        frontend=INTERNAL,
        description=(
            "Folds cross-tab profile signals (migration 0226) into core memory "
            "operations and preference suggestions the user confirms (0228)."
        ),
        user_facing=False,
    ),
    "memory_review": PromptUsageMeta(
        agent="memory_review",
        route=INTERNAL,
        backend="app/agents/memory_review.py",
        trigger="Nightly cron, each account about once a week (app.cron.run_maintenance)",
        frontend=INTERNAL,
        description=(
            "Removes or corrects coach memory entries that are out of date, "
            "contradicted, duplicated or expired. Never adds; never touches "
            "pinned entries (migration 0286)."
        ),
        user_facing=False,
    ),
    "coach_extractor": PromptUsageMeta(
        agent="coach_extractor",
        route=INTERNAL,
        backend="app/agents/coach_extractor.py",
        trigger="Coach drawer closed (background)",
        frontend=INTERNAL,
        description="Proposes roles / achievements / positioning from chat",
        user_facing=False,
    ),
    # ── Mock interview ────────────────────────────────────────────────────
    "interview_mock_questions": PromptUsageMeta(
        agent="interview_mock_questions",
        route="POST /api/mock-interview/sessions",
        backend="app/agents/interview_mock.py",
        trigger="Start a mock interview",
        frontend="pages/JobDetail.tsx (mock interview)",
        description="Generates mock-interview questions",
        user_facing=True,
    ),
    "interview_mock_feedback": PromptUsageMeta(
        agent="interview_mock_feedback",
        route="POST /api/mock-interview/sessions/{id}/turns",
        backend="app/agents/interview_mock.py",
        trigger="Submit a mock-interview answer",
        frontend="pages/JobDetail.tsx (mock interview)",
        description="Scores a mock-interview answer",
        user_facing=True,
    ),
    # ── Internal guards / classifiers ─────────────────────────────────────
    "intent_classifier": PromptUsageMeta(
        # The call() literal is "classifier" (classifier.py), not the kind name —
        # llm_usage.agent rows land under "classifier", so the panel must key on it.
        agent="classifier",
        route=INTERNAL,
        backend="app/agents/classifier.py",
        trigger="Pre-classify user intent",
        frontend=INTERNAL,
        description="Classifies user intent before routing",
        user_facing=False,
    ),
    "topic_classifier": PromptUsageMeta(
        agent="topic_classifier",
        route="POST /api/coach/sessions/{id}/messages (pre-gate)",
        backend="app/agents/topic_classifier.py",
        trigger="Every coach message (off-topic gate)",
        frontend=INTERNAL,
        description="Blocks off-topic coach messages",
        user_facing=False,
    ),
    "safety_distress": PromptUsageMeta(
        agent="safety_distress",
        route="POST /api/coach/sessions/{id}/messages (pre-gate)",
        backend="app/agents/safety.py",
        trigger="Every coach turn (distress check)",
        frontend=INTERNAL,
        description="Detects user distress for the crisis handoff",
        user_facing=False,
    ),
}
