# Model lab test suites — made-up fixtures

Everything in this folder is invented. These people, companies and job ads do
not exist. The Model lab sends them to OpenRouter's EU endpoint through the
`clarumen-lab` workspace, whose providers may keep prompts for abuse
monitoring, so **never put real user data here**.

* `personas.yaml` — fake candidates. Each one becomes the same "candidate
  strategy library" block the real agents get from `_strategy_context`
  (contact, Career Base, education, master CV, achievement library,
  positioning), so a test case sees what a real call would see.
* `jobs.yaml` — fake job ads.
* `cases.yaml` — the test cases. Each names a prompt (`kind`), the persona /
  job it uses, any extra input, and the automatic `checks`.

Run them from Admin → Model lab → Test suites, in one of two modes:

* **Compare models**: up to 3 models, each on every selected case.
* **Compare makers**: up to 5 makers (lanes), each a Small / Medium / Large
  set of models. Every case runs on each maker's model for the case's size
  class (`services/model_classes.py::PROMPT_CLASS`; a batch can move a kind
  to another class). One run compares makers at the size each task needs.

Both modes send what production would send: the Anthropic Messages API with
`agents.request_options()` and the prompt kind's `thinking_effort`. Cost and
time are what production would pay and wait. A case for a new prompt kind
also needs the kind in `PROMPT_CLASS`; `tests/services/test_model_lab_lanes.py`
fails until it has one. It also needs a builder in `services/model_lab_suite.py::_BUILDERS`
that copies the agent's own request code; where it can, `tests/services/test_model_lab_suite.py`
compares the builder with the production function on the same input.

Adding a case is a YAML edit:
no code change unless it targets a prompt kind the runner does not know yet
(see `services/model_lab_suite.py::_BUILDERS`).

## Check types

Every check may carry `why:` (shown in the UI as the check's label).

| type | params | passes when |
|---|---|---|
| `json` | — | output parses as JSON (fences / stray prose tolerated, like production) |
| `json_has` | `keys` | JSON object has every key |
| `json_value` | `path` (dotted), one of `equals` / `in` / `min` / `max` / `contains` | the value at `path` matches |
| `json_len` | `path` (optional), `min` / `max` | the list (at `path`, or the root) has that many items |
| `contains_any` | `values` | output mentions at least one (case-insensitive) |
| `contains_all` | `values` | output mentions all of them |
| `not_contains` | `values` | output mentions none of them |
| `regex` / `not_regex` | `pattern` | pattern found / not found (case-insensitive, multiline) |
| `min_words` / `max_words` | `n` | word count bound |
| `max_questions` | `n` | at most n question marks (coach: one question at a time) |
| `language` | `lang` (en/it/es/fr/de) | most common-word hits are in that language |
| `stage_sentinel` | — | coach reply ends with `<<stage:goal|reality|options|will|other>>` |
