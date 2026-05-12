# Agents

All LLM tasks live in `backend/app/agents/`. Each agent is a Python module with one primary function that takes structured inputs, calls the Anthropic API, and returns validated output.

## Agent inventory

| File | Task | Input | Output |
|------|------|-------|--------|
| `normalizer.py` | Parse a raw job ad into structured JSON | Raw ad text | `NormalizedJob` schema |
| `assessor.py` | Score a job against the career base | Job + full career base | `AssessmentResult` schema |
| `tailoring.py` | Generate a tailored CV for a specific role | Job + assessment + master CV variant | Markdown CV |
| `interview.py` | Generate interview prep for a job | Job + assessment + career base | Markdown notes |
| `coach.py` | Career coaching conversation turn | Conversation history + career base | Assistant message |
| `cv_splitter.py` | Split a pasted CV into themed master CV drafts (per-profile, slot-based) | Raw CV text | Three `MasterCV` slot drafts |
| `classifier.py` | Classify a job by type, seniority, domain | Normalized job | Classification labels |
| `enrich.py` | Enrich a job record with additional context | Normalized job | Enriched fields |
| `linkedin.py` | Generate a LinkedIn summary update | Career base | Markdown summary |
| `pricing.py` | Estimate compensation range for a role | Job + location | Comp estimate |
| `safety.py` | Content safety check before sending to LLM | Any text | Pass / flagged |

## Common patterns

### Prompt caching

The shared helper `_strategy_context(db, profile_id)` in `backend/app/agents/__init__.py` loads every per-profile asset (Career Base, master CVs, achievements, positioning, personality results — Big5, RIASEC, Schwartz, WLCS) and assembles a single markdown context block. Every agent that needs profile context passes it as the **second system block** with ephemeral cache:

```python
system = [
    {"type": "text", "text": AGENT_SYSTEM_PROMPT},  # task prompt, small
    {"type": "text", "text": strategy, "cache_control": {"type": "ephemeral"}},
]
```

Anthropic caches the strategy block across requests for the same profile (~80% cost reduction on repeated calls). The cache is automatically invalidated when any underlying asset is edited (since the assembled text changes). Personality results are rendered with brief interpretive guidance for the model.

### JSON output validation

Agents that return structured data (assessor, normalizer) validate the LLM response against a Pydantic model. If parsing fails, the agent retries once with a stricter instruction. If it fails again, it raises a `ValueError` that surfaces to the API layer as a 500.

```python
try:
    result = AssessmentResult.model_validate_json(raw_response)
except ValidationError:
    # retry with stricter prompt
    ...
```

### Thinking budget

Different tasks get different Claude thinking budgets, trading cost for reasoning depth:

| Task | Budget |
|------|--------|
| Job normalization | Low (fast, structured extraction) |
| CV tailoring | Medium |
| Assessment | High (the differentiator — needs deep reasoning) |
| Interview prep | Medium |
| Coaching turn | Medium |

### Model

All agents use `claude-opus-4-7` via the `LLM_MODEL` env var. Configured centrally in `agents/__init__.py::_default_model()`. Don't hardcode model strings in individual agent files. An LLM model audit (Phase 2 roadmap) will route cheaper operations (classification, CV splitting) to faster/smaller models.

### Coach session persistence

The career-coach conversation is persistent. `coach_sessions` table stores the message array, phase (chat/synthesis), focus notes, and synthesis output. The API layer (`backend/app/api/coach.py`) owns five endpoints: `GET /coach/sessions/current`, `POST /coach/sessions`, `POST /coach/sessions/{id}/message`, `POST /coach/sessions/{id}/synthesize`, `POST /coach/sessions/{id}/close`. The frontend hydrates from the latest open session on mount, so a refresh resumes mid-chat.

### Prompts location

All agent prompts live as `PromptTemplate` rows in the database, fetched per-call via `_prompt(db, kind)` with a 60s in-memory cache. Editable via the admin UI at `/admin/prompts`. Known kinds: `normalize_ad`, `assessment`, `tailoring`, `interview_prep`, `coach_system`, `coach_synthesis`, `cv_splitter`, `cover_letter`.

**Language flow (Phase 1.5 i18n — two-knob model since 0028).** Two account-level preferences drive the language choices: `accounts.interface_language` (UI + coach + magic-link email + personal-artefact agents) and `accounts.cv_language` (default language for generated CVs + cover letters; typically `'en'` as a business default).

`backend/app/agents/__init__.py::_language_directive(language)` returns a system-block string instructing the model to respond in the named language while keeping JSON keys, enum values, slot identifiers, tier letters, and proper nouns in their original form. `_language_directive("en")` and `_language_directive(None)` both return `None` — English is the prompts' default voice, so no extra instruction is appended.

Personal-artefact agents (coach, assessor, interview prep, cv splitter) call `_language_directive(_account_interface_language(db, profile_id))` and append it to their `system_blocks` list.

Job-artefact agents (tailoring, cover_letter) accept an optional `target_language` parameter; the API endpoints' request body also accepts `target_language`. Resolution order: `body.target_language` → `_account_cv_language(db, profile_id)` (default). The frontend confirmation modal in `TailoringView` / `CoverLetterView` (Phase B) sets `body.target_language` when the user picks the JD's language for a specific call, otherwise the agent defaults to the account's `cv_language`.

The `normalize_ad` agent does not receive the directive: its output JSON is a fixed schema and its prompt instead detects the JD's language as one of its output fields (`detected_language` ∈ `{en, it, es, fr, de, pt, nl}`). `jobs.detected_language` is persisted but does NOT drive any agent output directly — the frontend uses it to trigger the per-job confirmation prompt when it differs from the account's `cv_language`. Every save (or revert) archives the previous content into `prompt_template_versions` and bumps the row's `version` counter — admins can view a side-by-side diff and one-click revert to any prior version. The `_PROMPT_CACHE` is invalidated on every mutation. There are no remaining hardcoded prompts in any agent module.

As of migration `0024_seed_cv_splitter_prompt`, every agent prompt lives in the DB. Migrations `0019` (coach) and `0024` (CV splitter) moved the last two hardcoded prompts into `prompt_templates`; `agents/coach.py` and `agents/cv_splitter.py` now both read via `_prompt(db, kind)` like every other agent. Migrations `0020`-`0023` carry the Phase 1.6 #3 domain-expert rewrites for tailoring, normalizer, assessor, and interview prep — each archives the previous content as a prior version row before overwriting, so admins can revert from `/admin/prompts` if a rewrite degrades quality on real inputs.

### Coach prompt architecture (Phase 1.6 #3, May 2026)

The coach prompt is built around four formal frameworks rather than ad-hoc rules:

- **Persona** — ICF Professional Certified Coach competencies + motivational interviewing + positive psychology. Style: Tim Urban's clarity, Esther Perel's depth, Brené Brown's directness.
- **OARS toolkit** (motivational interviewing) — Open questions, Affirmations, Reflections (must paraphrase or quote the user's actual words), Summaries every 3-4 exchanges.
- **GROW session arc** — Goal → Reality → Options → Will. Each stage has an explicit progression signal; no skipping.
- **Personality data weaving** — top-2 Schwartz PVQ-21 values surfaced as connections in 2-3 reflections; WLCS-16 locus-of-control calibrates agency vs constraint framing without labelling the user.

**Depth signal for synthesis** (replaces the previous 6-10 turn count): the coach is ready to synthesise only when the user has named all three of: ≥1 concrete energiser, ≥1 concrete drain, ≥1 specific constraint. Until then, keep exploring the missing one.

**Synthesis output contract**: every direction's `rationale` field must contain ≥2 verbatim user quotes in double quotation marks; directions without real quote support are dropped. This kills fabricated rationales.

The SCOPE block (career-related topics only, polite refusal otherwise) is unchanged from Phase 1.6 #1 — the Haiku topic classifier in `agents/topic_classifier.py` is tuned to match it exactly.

## Adding an agent

1. Create `backend/app/agents/my_task.py`
2. Define a function: `async def run(input: MyInput, profile: Profile, db: Session) -> MyOutput`
3. Use the Anthropic client from a shared module (don't instantiate it per-call)
4. Validate structured output with a Pydantic schema
5. Call it from the relevant API route in `app/api/`
6. Add it to the inventory table above

## Cost tracking

Token usage is logged per call. The `budget.py` service tracks cumulative cost per profile and can enforce per-profile spending limits (configurable via platform settings).
