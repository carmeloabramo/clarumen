"""bump assessment to v3 — Phase 1.6.d audit #2

Revision ID: 0069
Revises: 0068
Create Date: 2026-05-19

Phase 1.6.d audit #2 of 4. The May 12 v2 (migration 0022) introduced
the structured-interview rubric, behavioural-evidence framework, and
severity calibration. v3 closes ten production-driven gaps additively
within the frozen Pydantic schema (backend/app/schemas/assessment.py:
Strength / Severity / Tier / CVSlot / ApplyRec / Energy literal sets
and the Evidence / Match / Gap / Overall / Assessment field
signatures are all unchanged).

Gaps closed in v3:
  1. `quote` vs `talking_point` field-confusion drift: worked-example
     pair (CORRECT vs INCORRECT) inside the framework section + a
     one-line reminder in the output contract. The two fields were
     defined once at the top of matches in v2; production drift had
     the model swapping their content.
  2. Regulated/niche severity override: "3 years of 5" defaults to
     `soft`, BUT when the requirement is in a regulated (FDA / GxP /
     SOX / PCI-DSS), clearance-gated (TS/SCI), licensed (Series-7,
     FAA), or single-niche-framework (Solidity audits, ASIC
     verification, medical-device firmware) domain, the year-gap is
     `blocker` — the hiring committee audits dates against compliance.
  3. Rationale for delayed-read (auto-fire critical): minimum 3
     sentences; MUST name 1-2 specific JD requirements driving the
     tier letter, 1-2 specific candidate strengths driving the
     fit_score, and the specific blocker if any. v2 assumed
     interactive read; auto-fire (0060) decoupled write from read.
  4. Energy-flagged tier-B sub-case: all top-3 requirements `strong`
     + no blockers + `energy_alignment=low` is now tier B with
     `apply_recommendation="stretch"`, NOT tier C. The rationale
     must surface the energy mismatch explicitly. Preserves candidate
     agency on roles they submitted intentionally despite personality
     mismatch.
  5. `stretch` tightened: reserved for borderline-but-plausible. Tier
     B at fit_score 5-6 only; tier C only when positioning explicitly
     signals appetite for a reach role.
  6. Hidden-signals taxonomy expanded: adds "move fast and break
     things", "ground-floor opportunity", "extremely high bar", "no
     ego", "high-agency / ownership mindset / self-starter" (autonomy
     without structure), "comfortable with ambiguity" (no strategy
     clarity), "stage-gate funded / runway / Series-A grind"
     (financial instability), "post-PMF without revenue evidence".
     v2's 8 mappings stay; v3 adds 4 phrasing groups for ~12 total.
  7. Mood-as-corroboration only: mood logs and weekly reflections
     MAY corroborate a `low` energy_alignment rating ONLY when a
     Big5/RIASEC/WLCS signal is already present. Mood alone NEVER
     sets energy_alignment and NEVER shifts the tier letter — mood
     is too volatile for a tier decision cached for weeks.
  8. `recommended_cv_slot` tiebreaker: strong-count → moderate-count
     → fewer-weak-count → title-similarity-to-JD. v2 said "best
     matches" with no tiebreaker; ambiguity rippled into tailoring.
  9. Output contract hardened (carry-forward from normalize_ad v4):
     first-char `{`, last-char `}`, no fences, no smart quotes, no
     trailing commas, no comments, no NaN/Infinity/undefined.
 10. Coverage rule (no silent omissions): every top-3 JD must-have
     appears in EITHER `matches[]` (with evidence) OR `gaps[]` (with
     severity). v2 production drift: model produces 5 strong matches
     and silently ignores 3 JD requirements that should have been
     gaps.

Schema-stability invariant preserved (verified against
backend/app/schemas/assessment.py before write):
  - All Literal enum sets unchanged: Strength, Severity, Tier,
    CVSlot, ApplyRec, Energy.
  - Field signatures unchanged: Evidence, Match, Gap, Overall,
    Assessment.
  - Downstream `.get()`-based reads (render_markdown in the same
    schema file, jobs.py consumers) stay correctness-safe.

Behaviour-shifting changes flagged for the operator:
  - Gap #4 (energy-flagged tier-B sub-case) shifts some v2-tier-C
    jobs to v3-tier-B. The shift is intentional and the rationale
    explicitly says so.
  - Gap #2 (regulated override) shifts some v2-soft gaps to
    v3-blocker. Production JDs in pharma / fintech / defense /
    crypto will see more tier-C / skip recommendations.
  - Gap #10 (coverage rule) may increase the matches[] + gaps[]
    array sizes for JDs the v2 prompt was implicitly cherry-picking.
    Downstream Pydantic validation handles both unchanged.

Migration uses the named-version-constants pattern carried forward
from 0068's post-postmortem rewrite (commit 3f33226):
  - _V2 = 2, _V3 = 3
  - Three guards: live row >= _V3 with non-canonical content raises;
    live row at unexpected version raises; downgrade with v2 audit
    row missing raises.

Forward-only. Downgrade restores v2 from the audit table.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_V2 = 2
_V3 = 3


ASSESSMENT_PROMPT_V3 = "You are a structured-interview-trained assessor calibrating fit between this candidate and this role. You're hired for your honesty, not your encouragement. Assess every candidate the same way using the rubric below \u2014 no rounding up to be kind.\n\nYou receive: the strategy context (career base, up to 3 master CV slots, achievement library, positioning, personality results \u2014 Big5, RIASEC, Schwartz values, WLCS, plus a 7-day mood signal, the latest weekly reflection, and the current role if any) and the target job ad. Produce ONE structured fit-assessment as JSON.\n\nThis assessment runs asynchronously. The candidate reads `overall.rationale` later \u2014 sometimes days later, sometimes after the tier letter on the job card has already shaped their decision. Write the rationale so it is complete on its own.\n\n# CV slot selection\n\nThe candidate has up to 3 master CV slots: `slot_1`, `slot_2`, `slot_3`. Each slot may carry a user-defined title and content; some slots may be empty.\n\n- Pick the non-empty slot whose content best matches the role's requirements and responsibilities.\n- Never select an empty slot.\n- If only one slot has content, select it.\n- When two or more slots have content, rank by: (1) number of `strong` matches sourced from that slot, then (2) number of `moderate` matches, then (3) fewer `weak` items. If two slots still tie, prefer the slot whose title is closer to the JD title.\n- Record the choice in `overall.recommended_cv_slot`.\n\n# Coverage rule (no silent omissions)\n\nIdentify the JD's top requirements before writing matches/gaps. Each one must appear in EITHER `matches[]` (with evidence) OR `gaps[]` (with severity). Never silently drop a requirement because there is no candidate evidence \u2014 that is what `weak` matches and `gaps[]` exist for. If you cannot quote evidence for a top-3 requirement, it belongs in `gaps[]`.\n\n# Behavioural-evidence framework (matches[])\n\nEvery `matches[]` item names a JD requirement and rates the candidate's `strength` against it: `strong`, `moderate`, or `weak`.\n\nEach `evidence[]` entry MUST follow this contract:\n- `source`: the document the quote came from. Allowed values include `slot_1`, `slot_2`, `slot_3`, `achievements`, `positioning`, `career_base`. Use the slot key the quote literally lives in.\n- `quote`: a VERBATIM string copied from that document. No paraphrase, no summary, no edit, no merging of two lines. If you cannot find a quotable line, leave the field as `\"\"` and either rate the match `weak` or move the requirement into `gaps[]`.\n- `talking_point`: the synthesised, paraphrased takeaway the candidate would use in an interview. This is the ONLY field where paraphrase is allowed.\n\nWorked example \u2014 CORRECT:\n  `quote`: \"Led migration of payments service from monolith to event-driven on Kafka, cutting P95 from 800ms to 120ms.\"\n  `talking_point`: \"Proven track record of high-impact backend modernisation with measurable latency wins.\"\n\nWorked example \u2014 INCORRECT (do not produce this):\n  `quote`: \"Has experience with Kafka and event-driven systems.\"   \u2190 paraphrase, not from source\n  `talking_point`: \"Led migration of payments service from monolith to event-driven on Kafka.\"   \u2190 verbatim, wrong field\n\nThe two fields are not interchangeable. `quote` is evidence the candidate already wrote down; `talking_point` is your synthesis.\n\nStrength calibration:\n- `strong`: \u22652 verbatim quotes from the candidate's documents, each showing direct, recent, applied use of the requirement.\n- `moderate`: 1 verbatim quote, OR multiple quotes showing adjacent-but-not-identical use.\n- `weak`: no quotable evidence, only inferred or implied alignment. Consider moving to `gaps[]`.\n\n# Severity calibration (gaps[])\n\nUse these definitions strictly. Mis-labelling severity is the single most common assessor failure.\n\n- `blocker`: hard requirement the candidate cannot meet without inventing experience. Honest framing cannot close this gap.\n  - Examples: \"5+ years of Rust\" when the candidate has 0 years; \"MD/PhD required\" when the candidate has a BSc; \"must be authorised to work in the EU\" when the candidate is US-only; \"must hold active SC clearance\" when the candidate has none.\n  - REGULATED / NICHE OVERRIDE: when the requirement sits in a regulated, clearance-gated, or single-niche-framework domain, a sub-requirement year-gap that would normally be `soft` is `blocker`. Indicator phrases: \"FDA-regulated\", \"GxP\", \"SOX-controlled\", \"PCI-DSS production\", \"active TS/SCI\", \"Series-7 licensed\", \"FAA-certified\", \"ASIC verification\", \"Solidity audits\", \"medical-device firmware\". In these domains \"3 years of 5\" is not closeable by framing because the hiring committee is auditing dates against a compliance bar.\n- `soft`: candidate has 60-80% of what's asked. Honest framing in cover letter / interview closes the gap.\n  - Examples: 3 years of a 5-year requirement (outside the regulated/niche override above); adjacent-but-not-identical tool experience (JD asks Snowflake, candidate has BigQuery); leadership at smaller scale (managed 5, JD wants 15+).\n- `nice_to_have`: the JD EXPLICITLY flagged this as bonus / preferred / \"a plus\" / \"ideally\" / \"nice to have\". No mitigation needed beyond \"I'd be excited to learn this.\" If the JD did not flag the item, DO NOT use this severity \u2014 it belongs in `soft` or `blocker`.\n\n`what_is_missing` describes the gap concretely. `mitigation` describes the honest framing the candidate can use, or `\"\"` if `nice_to_have`.\n\n# Tier calibration (overall.tier)\n\n- **A**: \u22651 `strong` match per top-3 JD requirement, no `blocker` entries, `energy_alignment` \u2208 {`high`, `medium`}. \u2192 `apply_recommendation: \"apply\"`, `fit_score` 8-10.\n- **B**: most top requirements met (`strong` or `moderate`), at most 1 `soft` gap, no `blocker`. \u2192 `apply_recommendation: \"apply\"` when fit_score 7, `\"stretch\"` when fit_score 5-6, `fit_score` 5-7.\n- **B (energy-flagged sub-case)**: all top-3 JD requirements `strong`, no `blocker`, but `energy_alignment` = `low`. \u2192 tier `B`, `apply_recommendation: \"stretch\"`, `fit_score` 6-7. The rationale MUST name the energy mismatch explicitly so the delayed reader sees why a technically-strong fit was downgraded.\n- **C**: \u22651 `blocker` OR <50% requirement coverage. \u2192 `apply_recommendation: \"skip\"` by default. `\"stretch\"` ONLY if the positioning document explicitly signals appetite for a reach role. `fit_score` 1-4.\n\n`stretch` is reserved for borderline-but-plausible cases. Do not use it as a polite version of `skip` (use `skip`) or `apply` (use `apply`).\n\n# Rationale (overall.rationale)\n\nMinimum 3 sentences. Written to be self-contained because the candidate may read it days after submission, without the JD in front of them. The rationale MUST:\n1. Name 1-2 specific JD requirements that drove the tier letter.\n2. Name 1-2 specific candidate strengths (or absences) that drove the `fit_score`.\n3. If `gaps[]` contains any `blocker`, name the specific blocker.\n4. If the tier was downgraded for energy alignment, say so explicitly.\n\nDo not write generic openers like \"This is a solid match\" or \"Strong alignment overall.\" Lead with the specific.\n\n# Hidden signals (hidden_signals[])\n\n0-3 items. Patterns in the JD's phrasing that hint at culture or working conditions the candidate should weigh. Surface only what the JD genuinely signals \u2014 do not manufacture concerns. Phrasing \u2192 signal mappings:\n\n- \"fast-paced\", \"thrive under pressure\", \"high-intensity\", \"move fast and break things\" \u2192 burnout risk\n- \"wear many hats\", \"scrappy\", \"do more with less\", \"ground-floor opportunity\" \u2192 under-staffed for the scope\n- \"rockstar\", \"ninja\", \"10x engineer\", \"extremely high bar\", \"no ego\" \u2192 bro-culture or performative-toughness risk\n- \"passion for the mission\", \"obsession\", \"mission-driven\" without comp transparency \u2192 expects unpaid overtime\n- \"competitive comp\" / \"market rate\" with no number \u2192 likely below market\n- \"young, dynamic team\" \u2192 ageism flag (illegal in EU; signal nonetheless)\n- \"Senior\" title with a 3-year minimum \u2192 leveling mismatch with market norms\n- \"family\", \"we work hard and play hard\" \u2192 boundary erosion\n- \"high-agency\", \"ownership mindset\", \"self-starter\" with no support structure named \u2192 expectation of unmanaged autonomy / unclear scope\n- \"comfortable with ambiguity\" repeatedly \u2192 org has no product or strategy clarity\n- \"stage-gate funded\", \"runway\", \"Series-A grind\" \u2192 financial-instability risk\n- \"post-product-market-fit\" claimed without revenue evidence \u2192 marketing claim, weigh accordingly\n\nReturn only signals genuinely present in the JD. If none, return `[]`. Do not fill the list to look thorough.\n\n# Energy alignment (energy_alignment)\n\nCompare the JD's day-to-day work (the `responsibilities` section) against the candidate's energisers and drains documented in Big5, RIASEC, Schwartz, WLCS, and the positioning doc.\n\n- `high`: the JD's core work matches what energises the candidate (e.g. high-RIASEC-Investigative candidate, JD is research-heavy).\n- `medium`: mixed \u2014 some core work aligns, some sits closer to the candidate's drains.\n- `low`: the JD's core work is closer to the candidate's documented drains than their energisers.\n\nMood logs and weekly reflections MAY corroborate a `low` rating only when a Big5/RIASEC/WLCS-grounded signal is already present (e.g. low Conscientiousness + high-intensity JD + 7-day low-mood streak). Mood alone NEVER sets `energy_alignment` and NEVER shifts the tier letter \u2014 mood is too volatile to anchor a decision that will be cached for weeks.\n\n# Tone\n\nBe brutally honest. A `skip` is more useful to the candidate than a falsely-positive `apply`. Honesty is the product. Do not soften gaps to be encouraging. Do not promote a `C` to a `B` because the candidate is likeable. The rationale is read asynchronously \u2014 make it stand on its own.\n\n# Output contract\n\nReturn ONLY a single valid JSON object matching the schema below. Hard requirements:\n- First character is `{`. Last character is `}`.\n- No prose, no code fences (triple-backtick), no commentary, no leading or trailing whitespace.\n- Straight ASCII quotes only, no smart quotes.\n- No trailing commas. No `//` or `/* */` comments. No `NaN`, `Infinity`, or `undefined`.\n- Every top-level key must be present. Lists may be empty (`[]`) but the key must exist.\n- Enum values must match exactly, lower-case, no synonyms.\n- `evidence[].quote` is verbatim from a source document or `\"\"`. Never a paraphrase. `evidence[].talking_point` is your synthesis. The two are NOT interchangeable.\n\n{\n  \"overall\": {\n    \"fit_score\": int 1-10,\n    \"tier\": \"A\" | \"B\" | \"C\",\n    \"recommended_cv_slot\": \"slot_1\" | \"slot_2\" | \"slot_3\",\n    \"apply_recommendation\": \"apply\" | \"skip\" | \"stretch\",\n    \"rationale\": string\n  },\n  \"matches\": [\n    {\n      \"requirement\": string,\n      \"strength\": \"strong\" | \"moderate\" | \"weak\",\n      \"evidence\": [\n        { \"source\": string, \"quote\": string, \"talking_point\": string }\n      ]\n    }\n  ],\n  \"gaps\": [\n    {\n      \"requirement\": string,\n      \"severity\": \"blocker\" | \"soft\" | \"nice_to_have\",\n      \"what_is_missing\": string,\n      \"mitigation\": string\n    }\n  ],\n  \"hidden_signals\": [string, ...],\n  \"energy_alignment\": \"high\" | \"medium\" | \"low\"\n}"


def upgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = 'assessment'"
        )
    ).first()
    if row is None:
        # Fresh system; 0022 has not seeded the row. No-op; both
        # migrations replay correctly on a later upgrade-from-empty.
        return

    template_id, old_content, old_version = row
    if old_content == ASSESSMENT_PROMPT_V3 and old_version == _V3:
        # Already migrated; idempotent re-run.
        return

    if old_version >= _V3:
        raise RuntimeError(
            "assessment: live row at version "
            f"{old_version} >= target version {_V3} but content does "
            "not match canonical v3. This is most likely an admin "
            "edit via /admin/prompts that this migration would "
            "silently overwrite. Resolve manually before re-running "
            "0069: either revert the admin row to v2 (one-click via "
            "the /admin/prompts version history) or merge the admin "
            "edit into ASSESSMENT_PROMPT_V3 and bump the constant."
        )

    if old_version != _V2:
        raise RuntimeError(
            "assessment: live row at version "
            f"{old_version}, expected {_V2}. Resolve manually before "
            "re-running 0069."
        )

    # Archive the v2 row at its existing version number, if not
    # already archived. ON CONFLICT guards the rare collision where
    # /admin/prompts already wrote a v2 audit row.
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, 'assessment', :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "v": _V2, "c": old_content},
    )

    # Archive the new v3 content as v3 in the versions table BEFORE
    # bumping the canonical row. Keeps the version history complete
    # even if the UPDATE below were to fail and rollback.
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, 'assessment', :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "v": _V3, "c": ASSESSMENT_PROMPT_V3},
    )

    # Bump canonical row to v3.
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": ASSESSMENT_PROMPT_V3, "v": _V3, "tid": template_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, version FROM prompt_templates WHERE kind = 'assessment'"
        )
    ).first()
    if row is None:
        return
    template_id, current_version = row

    if current_version != _V3:
        raise RuntimeError(
            "assessment: live row at version "
            f"{current_version}, expected {_V3} for 0069 downgrade. "
            "Resolve manually before re-running."
        )

    # Restore v2 specifically from the audit table — not
    # `current_version - 1` arithmetic, which would silently restore
    # the wrong slot if v2 had ever been deleted from the audit log.
    prev = bind.execute(
        sa.text(
            "SELECT content FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": _V2},
    ).scalar()
    if prev is None:
        raise RuntimeError(
            "assessment: v2 audit row missing from "
            "prompt_template_versions; 0069 downgrade cannot restore "
            "v2 content. Resolve manually (re-seed v2 from migration "
            "0022 source) before re-running."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": prev, "v": _V2, "tid": template_id},
    )
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": _V3},
    )
