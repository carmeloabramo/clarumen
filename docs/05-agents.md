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
| `cv_splitter.py` | Split a pasted CV into three role-type variants | Raw CV text | `{transformation, systems, product}` markdown |
| `classifier.py` | Classify a job by type, seniority, domain | Normalized job | Classification labels |
| `enrich.py` | Enrich a job record with additional context | Normalized job | Enriched fields |
| `linkedin.py` | Generate a LinkedIn summary update | Career base | Markdown summary |
| `pricing.py` | Estimate compensation range for a role | Job + location | Comp estimate |
| `safety.py` | Content safety check before sending to LLM | Any text | Pass / flagged |

## Common patterns

### Prompt caching

Career base assets (master CVs, achievement library, positioning doc, personality results) are large and static per profile. They're sent as a cached system block on every call that needs them, so Anthropic caches them across requests. This cuts cost ~80% for repeated calls against the same profile.

```python
messages = [
    {
        "role": "user",
        "content": [
            {
                "type": "text",
                "text": career_base_text,
                "cache_control": {"type": "ephemeral"},  # Anthropic prompt cache
            },
            {
                "type": "text",
                "text": task_specific_prompt,
            },
        ],
    }
]
```

The cache is invalidated when any career base asset is edited. The next call re-warms it (one full-cost call), after which it's cached again.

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

All agents use `claude-opus-4-7`. The model is configured centrally — don't hardcode model strings in individual agent files.

## Adding an agent

1. Create `backend/app/agents/my_task.py`
2. Define a function: `async def run(input: MyInput, profile: Profile, db: Session) -> MyOutput`
3. Use the Anthropic client from a shared module (don't instantiate it per-call)
4. Validate structured output with a Pydantic schema
5. Call it from the relevant API route in `app/api/`
6. Add it to the inventory table above

## Cost tracking

Token usage is logged per call. The `budget.py` service tracks cumulative cost per profile and can enforce per-profile spending limits (configurable via platform settings).
