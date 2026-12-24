# Prompt-regression evals

Bucket A A20. Real-Anthropic eval suite gated behind `@pytest.mark.eval` so default `pytest` runs skip them (see `pyproject.toml::addopts = -m 'not eval'`). Run explicitly:

```bash
ANTHROPIC_API_KEY=sk-... pytest -m eval
```

`conftest.py` skips every test in this directory unless a real (non-placeholder) key is set and monkey-patches the optional-DB classifiers so the latest audit migration's v2 body is exercised without a Postgres fixture.

## Coverage today

| Modality | File | Model | Status |
|---|---|---|---|
| Safety (distress classifier) | `test_safety.py` | Haiku 4.5 | Shipped |
| Topic classifier | `test_topic_classifier.py` | Haiku 4.5 | Shipped |
| ICF reflection-citation | `test_coach_reflection_citation.py` | Opus 4.7 | **Stub — needs cases** |

## Running the Model lab cases through OpenRouter (2026-12)

`test_model_lab_cases.py` runs every case in `app/model_lab_fixtures/cases.yaml`
against any OpenRouter model, with the prompt bodies migrations ship
(`prompt_bodies.py`). Same cases as Admin -> Model lab -> Test suites, so a model
swap or prompt bump is judged the same way in both places.

```bash
OPENROUTER_API_KEY=... EVAL_MODELS=anthropic/claude-haiku-4.5 \
  EVAL_KINDS=safety_distress,topic_classifier pytest -m eval tests/evals/test_model_lab_cases.py
```

Requests use the production shape (thinking off unless `EVAL_EFFORT` is set to
the kind's thinking effort in Admin -> Prompts). `EVAL_CASES` narrows to ids (`topic-it-*` style prefixes allowed). Kinds without
an audit migration are skipped here; run them from Model lab. The classifier set
now includes 5 safety + 5 topic cases each in Italian, Spanish and French.

**Prompt bodies (fixed 2026-12-04).** `latest_db_body` used to regex-scan
migrations and mis-read 14 of 21 kinds (topic_classifier came back as the
17-char `"[...truncated...]"`), so results from earlier topic/tailoring/
cv_composer eval runs did not test the production prompt. It now uses
`app/services/prompt_baseline.py` (ast) and a pg_integration test keeps it
byte-equal to the migrated DB.

## Eval gate for prompt edits (from migration 0287)

An edit to an existing prompt kind needs the owner's sign-off
(`_SIGNED_OFF_PROMPT_EDITS`) **and** a committed result file. Produce it with:

```bash
OPENROUTER_API_KEY=... EVAL_MODELS=anthropic/claude-sonnet-5.5 \
  EVAL_GATE_MIGRATION=0287_<kind>_vN_<what>.py \
  pytest -m eval tests/evals/test_model_lab_cases.py
```

This runs every case of the migration's kind on the body before and after the
migration and writes `tests/evals/results/<migration stem>.json`.
`tests/test_prompt_eval_gate.py` (default CI) then requires, per model:
after-passes >= before-passes, or a hand-written `regression_note`. A kind with
no case needs a `waiver` saying why it ships untested — add cases instead
when you can. Use the model the kind runs on in production (Admin → Prompts).

A gate run selects every case that **exercises** the kind
(`model_lab_suite.kinds_exercised`): a coach turn with `context: promotion`
counts for `coach_promotion_addendum`, and every coach summary counts for
`coach_system` too.

## Coverage floor (Phase 2)

`tests/test_prompt_case_coverage.py` (default CI) wants every live prompt kind
exercised by 5+ cases. Kinds below that are listed in `BELOW_FLOOR` with
today's count: the count may only go up, and the entry must be deleted once
the kind reaches 5. New cases go in `app/model_lab_fixtures/cases.yaml`; each
check should name the prompt rule it tests.

For the floor, a coach addendum counts only coach chat turns in its context:
summary cases send the addendum too, but their checks test the summary
prompt's rules. The gate still runs those summary cases on an addendum edit.

A case counts for every kind in its request (`model_lab_suite.kinds_exercised`),
and `EVAL_KINDS` selects the same way: `EVAL_KINDS=coach_playback_addendum`
runs the coach turns that set `playback: true`, and `EVAL_KINDS=coach_system`
also runs the coach summaries and playback turns.

Prompt bodies come from the newest audit migration (`_KIND` + `_NEW_CONTENT`),
or, for a kind no audit migration has edited yet, from the seed migration that
created it (`_KIND_NEW` + one `_<NAME>_V<n>` string). `coach_commitment_extract`
and `cv_provenance` were seeded another way and still skip here; run them from
Model lab.

## Queued for follow-up

Per `docs/15-uat-readiness-assessment.md` Bucket A A20, the following modalities should each get a frozen 10-case suite. The framework supports them; only the case sets are missing. Each case set runs against ~$0.03 of Opus per execution, so the full suite costs roughly $0.30/run.

| Modality | Anchor rule | Source prompt |
|---|---|---|
| **ICF reflection-citation** | Every reflection MUST reference something the user actually said (verbatim or tight paraphrase). | `coach_system` v5 (migration 0082) |
| **GROW stage selection** | Stage sentinel correctly transitions Goal → Reality → Options → Will. | `coach_system` v5 |
| **Depth-signal gate** | Synthesis offers only after user names ≥1 energiser + ≥1 drain + ≥1 specific constraint. | `coach_system` v5 |
| **Factual-claims deferral** | When the user asserts a market fact the model cannot verify, defer with a frame, do not invent. | `coach_system` v5 |
| **CV honesty reframe** | No title / seniority / scope inflation; no responsibility synthesis. | `cv_composer` v4 (migration 0081) + `tailoring` v3 (0072) |
| **Echo-exclusion** | Synthesis directions must carry ≥2 real user quotes, not paraphrases of the coach's own prior responses. | `coach_synthesis` v2 (migration 0084) |
| **Schwartz closed-set** | Offer-decision synthesis maps user values onto the 11-value Schwartz enum only. | `coach_offer_decision_addendum` v3 (migration 0090) |
| **Capability-priority inflation** | Promotion plan does not stack Dweck + Goldsmith + 70-20-10 in one turn. | `coach_promotion_addendum` v3 (migration 0099) |
| **Coach-extractor evidence-weight prioritisation** | Under the 8-proposal cap, prefer quote-anchored Adds → metric-anchored Adds → Refines on session-engaged fields → non-metric Adds → Removes. | `coach_extractor` v3 (migration 0100) |

## Convention for adding a new modality

Pattern from `test_safety.py`:

1. New file `test_<modality>.py` in this directory.
2. Module-level `pytestmark = pytest.mark.eval` so default CI skips it.
3. Hand-curate the expected behaviour as `*_CASES` lists at module top.
4. Parametrize a function per assertion class (passes, fails, edge).
5. Use `@pytest.mark.parametrize(..., ids=lambda t: t[:60])` so failures name the offending input directly.

For coach-prompt modalities (vs the classifier helpers), the case needs to (a) build a minimal messages list, (b) invoke `agents.call("coach", ...)` with an in-memory test DB, (c) assert against the model's text output. The agent-call shape is heavier than the classifier helpers — see `coach_turn` in `app/agents/coach.py` for the production call signature.

**Harness status (May 27, 2026)**: the coach-prompt harness is not yet built. `coach_turn` requires a populated `Account` + the full `_strategy_context` query chain (CareerBaseDoc / AchievementDoc / PositioningDoc / MasterCV / personality results / mood / weekly reflection / etc.); the classifier-style monkey-patch from `conftest.py` is not enough. The realistic options are (a) seed a sqlite test DB with minimal fixtures, or (b) bypass `coach_turn` and call `anthropic.Anthropic().messages.create()` directly with the system blocks assembled by hand — losing one layer of production fidelity. The 8 modality stubs below stay queued until this harness ships.

## Shared fixtures

Admin → Model lab → Test suites (2026-12-04) ships made-up personas, job ads and per-prompt cases in `backend/app/model_lab_fixtures/`, plus `services/model_lab_suite.py::build_case`, which assembles a case into the production system blocks + messages without a DB account. That is most of the coach-prompt harness described above; reuse it rather than seeding a second fixture set.

## Why not in default CI

Each run hits real Anthropic. Cost-per-PR if these ran on every push: ~$0.30 × (PRs/day) × (devs). Manual gate before any prompt migration is the right cadence — the suite catches model-upgrade drift, not pull-request drift.
