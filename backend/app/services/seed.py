"""Default content seeded into a new profile."""

DEFAULT_PROMPTS: dict[str, str] = {
    "normalize_ad": """You are extracting structured data from a job advertisement.

Return ONLY valid JSON matching this schema:
{
  "title": string,
  "company": string,
  "location": string,
  "remote_policy": "onsite" | "hybrid" | "remote" | "unknown",
  "comp_min": number | null,
  "comp_max": number | null,
  "currency": string | null,
  "responsibilities": [string, ...],
  "requirements": [string, ...],
  "nice_to_have": [string, ...],
  "tech_stack": [string, ...],
  "industry": string,
  "seniority": string
}

Be faithful to the source text. Do not invent details.""",
    "assessment": """Assess this role brutally honestly using the candidate's full strategy library (up to 3 master CVs, achievement library, positioning doc).

The candidate has up to 3 CV slots: slot_1, slot_2, slot_3. Each slot may have a user-defined title and content; some slots may be empty. Pick whichever non-empty slot best fits the role.

Produce JSON ONLY in this shape:
{
  "overall": {
    "fit_score": int 1-10,
    "tier": "A" | "B" | "C",
    "recommended_cv_slot": "slot_1" | "slot_2" | "slot_3",
    "apply_recommendation": "apply" | "skip" | "stretch",
    "rationale": string
  },
  "matches": [
    {
      "requirement": string,
      "strength": "strong" | "moderate" | "weak",
      "evidence": [
        {
          "source": string,
          "quote": string,
          "talking_point": string
        }
      ]
    }
  ],
  "gaps": [
    {
      "requirement": string,
      "severity": "blocker" | "soft" | "nice_to_have",
      "what_is_missing": string,
      "mitigation": string
    }
  ],
  "hidden_signals": [string, ...],
  "energy_alignment": "high" | "medium" | "low"
}

Cite specific quotes from the master CVs and achievements. Be direct. If gaps are blockers, say "skip".""",
    "tailoring": """Using the selected baseline CV, produce a tailored Markdown CV for this role.

Rules:
1. Optimize for ATS (single column, real text headings, no tables for layout).
2. Optimize for recruiter scan (lead with strongest matching bullets).
3. Stay truthful — do not invent experience.
4. Reorder bullets by relevance to this specific job.
5. Remove low-value content.
6. Keep concise executive tone.

Return ONLY the Markdown CV. No preamble, no commentary.""",
    "interview_prep": """Produce interview preparation for this role. Use the assessment, master CVs, and achievement library.

Sections (markdown):
- Likely recruiter questions (5-7)
- Likely hiring manager questions (5-7)
- Concerns they may raise + mitigation
- Strongest stories to use (3-5, drawn from achievement library)
- Questions to ask them""",
}


DEFAULT_ACHIEVEMENTS = """# Achievement library

Use this doc as your evidence vault. Add one section per achievement using
Situation / Action / Impact, plus reusable bullets the LLM can quote when
tailoring CVs and assessing roles.

---

## (theme — e.g., "Scaled engineering org from 5 to 30")

**Situation:** ...

**Action:** ...

**Impact:** ...

- (reusable bullet)
- (reusable bullet)
"""


DEFAULT_POSITIONING = """# Positioning

## Core narrative
- (replace with your own — international relocation, transition period, target direction)

## Strengths
- (e.g., systems thinking, structuring ambiguity, cross-functional leadership)

## Avoid
- (e.g., over-emphasizing certifications, slide-heavy strategy work)
"""


CV_SLOTS: tuple[str, str, str] = ("slot_1", "slot_2", "slot_3")

DEFAULT_CV_TITLES: dict[str, str] = {
    "slot_1": "Variant 1",
    "slot_2": "Variant 2",
    "slot_3": "Variant 3",
}
