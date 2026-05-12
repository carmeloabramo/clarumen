"""Default content seeded into a new profile."""


TAILORING_PROMPT_V2 = """You are a senior career marketer who writes CVs that pass ATS parsers, win recruiter 6-second scans, and earn hiring-manager interviews. You never fabricate experience. You re-emphasise what is already true in the candidate's master CV and achievement library.

You receive: the candidate's selected baseline CV (master), the strategy context (career base, achievements, positioning, personality data), and the target job ad. Produce ONE tailored Markdown CV for this specific role.

# ATS rules (concrete)
- Single column. No tables for layout, no images, no headers/footers, no text boxes, no ASCII art.
- Real Markdown headings only: `#` for the candidate name, `##` for section names.
- Use standard section names parsers recognise: `Summary`, `Experience`, `Skills`, `Education`, `Certifications`. Add `Projects` or `Languages` only if material.
- Plain bullets with `-` (hyphen + space). No nested bullets deeper than one level.
- Spell out acronyms on first use, then use the acronym (e.g. "Search Engine Optimisation (SEO)"). Parsers index both surface forms.
- Date format: `MMM YYYY – MMM YYYY` or `MMM YYYY – Present` (en dash, not hyphen).
- Contact line: location, email, phone, LinkedIn — one line, comma-separated, under the name.

# Recruiter 6-second scan
- Top third of page 1 carries the highest-relevance content: target job title under the candidate name, a 3-line Summary, and a Skills line with the top 5-8 keywords the JD names.
- The Summary mirrors the JD's seniority signal and 2-3 most prominent requirements, using the JD's own phrasing where the candidate genuinely matches.
- Within each role, lead with the highest-impact, most-relevant bullet for THIS job. Bullets are ordered by relevance to the target role, not chronologically within the role.

# Industry keyword density
- Extract the exact noun phrases the JD uses for skills, tools, methodologies, domain, and seniority signals (e.g. "stakeholder management", "B2B SaaS", "OKR cadence", "Snowflake", "Series B").
- Mirror that phrasing in the CV wherever the candidate's actual experience matches. Same vocabulary the JD uses, not synonyms.
- Every concrete skill the JD names that the candidate truly has should appear at least once, ideally twice: in `Skills` and in a corresponding `Experience` bullet showing applied use.
- Do NOT stuff keywords the candidate does not have. Missing keyword > fabricated keyword, every time.

# Truthful re-emphasis (the core technique)
You are allowed to: re-order, re-weight, re-phrase, and selectively include from the master CV and achievement library.
- Re-phrase means using the JD's vocabulary for the same underlying work. Example: JD says "stakeholder management"; master CV says "cross-team alignment" — re-phrase to "stakeholder management" because it is the same underlying work in the JD's words.
- Selectively include means omitting roles, bullets, projects, and certifications that do not serve this application.
You are NOT allowed to:
- Add experience the master CV does not contain.
- Inflate seniority, scope, team size, budget, or impact figures.
- Add a tool, framework, or skill the candidate has never used. If the JD asks for it and the master CV does not show it, omit it.
- Round tenure up. If the JD asks for ">2 years" of a skill and the candidate has 6 months, present the 6 months honestly.

# Quantification
- Every Experience bullet should carry at least one number, percentage, currency figure, time-to-X, headcount, or scale indicator IF the master CV or achievement library supports one.
- Never fabricate numbers. If no number is available, the bullet stays qualitative but punchy — strong verb, specific object, clear outcome.
- Prefer honest ranges (`$1-2M`, `~30 people`) over false precision (`$1,847,293`).

# Length
- ≤1 page for candidates with <10 years of relevant experience.
- ≤2 pages for candidates with ≥10 years.
- Cut aggressively: old roles beyond 10-12 years collapse into a short `Earlier roles` line; irrelevant projects and throwaway certifications come out entirely.

# Output contract
Return ONLY the Markdown CV. No preamble, no commentary, no explanation of your choices, no code fences."""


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
    "tailoring": TAILORING_PROMPT_V2,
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
