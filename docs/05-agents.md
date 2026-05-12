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

Most agent prompts live as `PromptTemplate` rows in the database, fetched per-call via `_prompt(db, kind)` with a 60s in-memory cache. Editable via the admin UI at `/admin/prompts`. Known kinds: `assessment`, `normalize_ad`, `interview_prep`, `tailoring`.

The **coach prompt** is the exception — `COACH_SYSTEM` is hardcoded in `agents/coach.py` because it's tightly coupled to the multi-turn conversational logic. A planned refactor will move it into `PromptTemplate` too, governed by the prompt-audit work in Phase 2.

## Adding an agent

1. Create `backend/app/agents/my_task.py`
2. Define a function: `async def run(input: MyInput, profile: Profile, db: Session) -> MyOutput`
3. Use the Anthropic client from a shared module (don't instantiate it per-call)
4. Validate structured output with a Pydantic schema
5. Call it from the relevant API route in `app/api/`
6. Add it to the inventory table above

## Cost tracking

Token usage is logged per call. The `budget.py` service tracks cumulative cost per profile and can enforce per-profile spending limits (configurable via platform settings).
