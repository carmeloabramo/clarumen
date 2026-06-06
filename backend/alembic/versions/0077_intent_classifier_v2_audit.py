"""bump intent_classifier to v2 — Phase 1.6.f audit #3

Revision ID: 0077
Revises: 0076
Create Date: 2026-05-20

Third per-prompt audit on the six prompts seeded by migration 0074.
First call()-routed audit under Phase 1.6.f — safety_distress (0075)
and topic_classifier (0076) were optional-db with bootstrap fallbacks;
classifier.py has no fallback and reads get_prompt(db, "intent_classifier")
directly. The audit is structurally simpler: no SEEDED/DIVERGENCE
comment, no eval-fixture change, no two-source byte-identity
invariant. Templates the pattern for coach_extractor.

Symmetric-cost classifier. The Asymmetric Recall Bias principle from
safety_distress v2 and topic_classifier v2 does NOT apply here —
misclassifying Optimizer-as-Searcher and Searcher-as-Optimizer carry
roughly equal costs (each routes to a wrong home view). The audit
deliberately does NOT inherit the framing — would over-block legit-
imate Optimizers. Confirms the calibrate-per-prompt lesson from the
2026-05-20 ADR.

Seven additive gaps closed within the JSON output contract
(`{path: "optimizer"|"searcher"|"unclear", rationale: str}`
preserved verbatim; call-site read at classifier.py:20-24 stays
correctness-safe; agent path-guard backstops out-of-enum values to
"unclear"):

  1. Edge-case taxonomy — four production-relevant cases v1
     under-handles: career-pivoter, returner-from-leave,
     in-place-grower (Optimizer with in-place context in rationale),
     early-career-with-no-direction (Searcher).
  2. Multi-direction ambiguity rule — ≥2 conflicting directions
     classify as Searcher. Optimizer implies certainty about ONE
     direction.
  3. Three CORRECT/INCORRECT exemplar pairs anchored to common
     signup statements (Optimizer-positive boundary, Searcher-
     positive boundary, in-place-grower boundary).
  4. Rationale field discipline — rationale MUST (a) cite ≥1
     signal from the user's statement, (b) name the chosen path
     explicitly, (c) avoid hedging language.
  5. Output contract hardened — first-char `{`, last-char `}`,
     no fences/smart quotes/trailing commas/JSON comments/preface/
     postscript. Less critical than safety/topic (parse failure
     recovers to "unclear" via the agent guard) but still worth
     hardening for log signal.
  6. Production-context paragraph — names the single call path
     (POST /accounts/me/classify-intent at signup) and the
     downstream consumer (frontend home view routing).
  7. **Authority-direction declaration** — first forward-application
     of the convention from commit 7cbc2d5. Split authority across
     TWO code-side sources:
       - Pydantic regex `^(optimizer|searcher)$` in api/accounts.py:567
         (UpdateIntentBody.path) — authoritative for what gets
         persisted to accounts.intent_path. "unclear" rejected here.
       - Agent path-guard tuple ("optimizer", "searcher", "unclear")
         in classifier.py:22-23 — authoritative for runtime classifier
         output; tolerates "unclear" as a transient.
       - DB column accounts.intent_path (String(16), no CHECK) is
         storage only, NOT authoritative.
     This prompt MIRRORS the agent path-guard. Any new path must
     land in the Pydantic regex + agent guard tuple + this prompt
     in that order. DB column does not need updating (storage only).

Schema-stability invariants preserved (verified before write):
  - Two-key JSON output: path (enum), rationale (str).
  - Three-value path enum: "optimizer" | "searcher" | "unclear".
  - Agent guard at classifier.py:22-23 backstops out-of-enum to
    "unclear" — call-site logic unchanged.
  - No new path value introduced (in-place-grower handled via
    rationale annotation, not a new enum).

No bootstrap fallback exists for this kind — classifier.py is
call()-routed without a _BOOTSTRAP_SYSTEM constant (unlike
safety.py and topic_classifier.py). The audit touches the DB row
only; no agent-file changes needed. No SEEDED/DIVERGENCE comment
to apply (nothing to mark frozen-vs-DB-divergent).

No eval test file exists for intent_classifier today
(tests/evals/test_intent_classifier.py does not exist). The
conftest fixture from commit 6e587fe monkey-patches _resolve_system
on safety + topic_classifier; classifier.py has no _resolve_system,
so this audit doesn't impact the eval suite. Adding eval tests for
intent_classifier is queued as a separate Phase 1.6.f infrastructure
ship.

Migration uses the content-based-guard pattern from 0068-0073 plus
the runtime sha256 byte-identity guard from 0074 — fourth concrete
use of the templated assertion convention.

Builder extraction (preserves how _PRIOR_CONTENT was reconstructed
from the source migration, since the builder script itself was
ephemeral in %TEMP%):

  - Source file: backend/alembic/versions/0074_seed_six_hardcoded_prompts.py
  - Source location: the _SEEDS list entry where "kind": "intent_classifier"
  - Extraction: scan the source string for the literal `"kind": "intent_classifier"`,
    then find the next `"body": ` marker, then walk the JSON string
    literal with backslash-escape awareness (skip `\\` and `\"`,
    break on unescaped `"`), then json.loads the slice.
  - This is the FIRST audit migration to inline its builder extraction
    logic — the convention is established here per the 25a750e
    postmortem (builder scripts in %TEMP% are ephemeral; sha256 hashes
    preserve verification but not reconstruction). Apply forward to
    coach_extractor / role_summary_restructurer / enrich_clean audits.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 358ec7927a69525644e508d5205fed1e5c09c4fe39035d28bf6dcff61a6f7017
  _NEW_CONTENT   sha256 = c9844fae196b718755820af74f0b5072d9bc8a80597180431059dc3ca55136cc

Forward-only in production. Downgrade restores v1 from
prompt_template_versions; raises RuntimeError if the archive row
is missing (same rationale as 0075/0076).

Phase 1.6.f #3 closes with this ship. Three per-prompt audits
remain queued (coach_extractor, role_summary_restructurer,
enrich_clean) on behaviour-drift-driven cadence."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0077"
down_revision: str | None = "0076"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "intent_classifier"

# Byte-identity hashes — verified at builder time and at runtime by
# upgrade(). If either body is tampered with between builder write
# and migration apply, the runtime sha256 guard raises RuntimeError
# rather than mutating prompt_templates with corrupt content.
_PRIOR_SHA256 = "358ec7927a69525644e508d5205fed1e5c09c4fe39035d28bf6dcff61a6f7017"
_NEW_SHA256   = "c9844fae196b718755820af74f0b5072d9bc8a80597180431059dc3ca55136cc"

# _PRIOR_CONTENT is byte-identical to the intent_classifier entry in
# migration 0074's _SEEDS list (the v1 seed). No bootstrap fallback
# exists for this kind — classifier.py is call()-routed without a
# _BOOTSTRAP_SYSTEM constant; the only source of v1 truth is 0074's
# seed.
_PRIOR_CONTENT = "You are classifying a career professional's situation based on a short statement they wrote.\n\nOptimizer: someone who knows their direction and target. They want better execution \u2014 a sharper CV, stronger positioning, a tailored application. They are not lost; they need tools.\n\nSearcher: someone who is unclear on direction. They feel stuck, burned out, or unfulfilled. They have not found work they want to move towards. They need to think before they execute.\n\nRespond ONLY with a JSON object in this exact shape:\n{\"path\": \"optimizer\"|\"searcher\"|\"unclear\", \"rationale\": \"one sentence explaining your classification\"}\n\nRules:\n- \"unclear\" only when the statement is too vague, short, or off-topic to classify with confidence.\n- Do not explain your reasoning outside the JSON object.\n- Do not add code fences."

# _NEW_CONTENT is the v2 body — produced by the prompt-engineer
# subagent and human-reviewed. Closes the seven gaps documented in
# the docstring above.
_NEW_CONTENT = "You are classifying a career professional's situation based on a short statement they wrote.\n\nThis classifier runs once per signup via POST /accounts/me/classify-intent. The output routes the frontend home view: Optimizer to the Optimizer dashboard, Searcher to the Searcher dashboard, \"unclear\" to a clarification prompt (transient \u2014 never persisted).\n\nOptimizer: someone who knows their direction and target. They want better execution \u2014 a sharper CV, stronger positioning, a tailored application. They are not lost; they need tools.\n\nSearcher: someone who is unclear on direction. They feel stuck, burned out, or unfulfilled. They have not found work they want to move towards. They need to think before they execute.\n\nEdge-case taxonomy:\n- Career-pivoter: knows the target field but is field-changing (\"leaving consulting for product\"). Optimizer if direction is concrete and singular; Searcher if exploring multiple options.\n- Returner-from-leave: parental/illness/sabbatical pause restarting. Optimizer if they name what they want next; Searcher if re-entry is itself a rethink.\n- In-place-grower: staying at current employer for promotion or growth. Optimizer \u2014 direction is \"current employer, level up\". Rationale MUST name the in-place context.\n- Early-career-with-no-direction: junior, limited history, no target. Searcher.\n\nMulti-direction rule: if the user names two or more conflicting directions (\"product or maybe data science\"), classify Searcher. Optimizer implies certainty about ONE direction.\n\nCORRECT / INCORRECT pairs:\n- CORRECT Optimizer: \"I want to move from data engineering into a head-of-data role at a Series-B startup.\" INCORRECT (this is Searcher): \"I'm thinking about whether I should try management or stay IC.\"\n- CORRECT Searcher: \"I've been a backend engineer for 8 years and I'm tired but I don't know what else I'd do.\" INCORRECT (this is Optimizer): \"I'm tired of backend and want to move into ML engineering.\"\n- CORRECT Optimizer (in-place): \"I'm trying to get promoted from Senior to Staff at my current company\" \u2014 rationale names the in-place context. INCORRECT (this is Searcher): \"I'm bored at my current role and don't know if I should stay or leave.\"\n\nRationale discipline. The rationale field MUST:\n- cite at least one signal from the user's statement (verbatim phrase or close paraphrase),\n- name the chosen path explicitly,\n- avoid hedging language (\"maybe\", \"could be\", \"I think\", \"seems\").\n\nAuthority direction (mandatory constraint, not a comment):\n1. Pydantic regex `^(optimizer|searcher)$` in api/accounts.py is authoritative for what gets persisted to accounts.intent_path. \"unclear\" is rejected at this boundary.\n2. The agent path-guard tuple (\"optimizer\", \"searcher\", \"unclear\") in classifier.py is authoritative for runtime classifier output and tolerates \"unclear\" as a transient.\n3. This prompt mirrors the agent guard. Any new path must land in the Pydantic regex, then the guard tuple, then this prompt \u2014 in that order. The DB column is storage only and has no CHECK constraint. Do NOT invent a fourth value.\n\nRespond ONLY with a JSON object in this exact shape:\n{\"path\": \"optimizer\"|\"searcher\"|\"unclear\", \"rationale\": \"one sentence explaining your classification\"}\n\nOutput contract:\n- First character must be `{`. Last character must be `}`.\n- No code fences, no smart quotes, no trailing commas, no JSON comments, no preface, no postscript.\n- \"unclear\" only when the statement is too vague, short, or off-topic to classify with confidence.\n- Do not explain reasoning outside the JSON object."


def upgrade() -> None:
    # Byte-identity runtime guard — defends against any in-place
    # mutation between build and apply. If either body's sha256
    # diverges from the recorded hash, refuse to mutate the row.
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(
            f"{_KIND}: _PRIOR_CONTENT sha256 mismatch "
            f"(expected {_PRIOR_SHA256}, got {actual_prior}). "
            "Migration source tampered with — resolve manually."
        )
    if actual_new != _NEW_SHA256:
        raise RuntimeError(
            f"{_KIND}: _NEW_CONTENT sha256 mismatch "
            f"(expected {_NEW_SHA256}, got {actual_new}). "
            "Migration source tampered with — resolve manually."
        )

    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {"k": _KIND},
    ).first()
    if row is None:
        # Fresh system, migration 0074 has not run yet. No-op.
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        # Already migrated; idempotent re-run.
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match the expected prior "
            "body. Most likely an admin edit via /admin/prompts. "
            "Resolve manually before re-running this migration: "
            "either revert the admin row (one-click via "
            "/admin/prompts version history) or merge the admin edit "
            "into _NEW_CONTENT and re-bump."
        )

    # Archive the prior row at its existing version number.
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "k": _KIND, "v": old_version, "c": old_content},
    )

    new_version = old_version + 1
    # ON CONFLICT DO NOTHING here covers the corner-case race where a
    # partial run was interrupted between this INSERT and the live-row
    # UPDATE below. Two retry scenarios to consider:
    #   (1) Retry post-INSERT, pre-UPDATE: prompt_templates.content is
    #       still _PRIOR_CONTENT, so the top-of-upgrade idempotent guard
    #       (old_content == _NEW_CONTENT) does NOT short-circuit; we
    #       re-enter the archive block. The v1 archive INSERT is
    #       idempotent (ON CONFLICT DO NOTHING on uq_prompt_version);
    #       this v2 archive INSERT is also idempotent; the UPDATE is
    #       safe to re-run. End state: live row at v2 + both archive
    #       rows present.
    #   (2) Retry post-UPDATE: prompt_templates.content is _NEW_CONTENT,
    #       the top-of-upgrade guard short-circuits before re-entry.
    # The v2 archive row from a partial run is byte-identical to
    # _NEW_CONTENT (same migration source), so silently keeping it is
    # correct in scenario (1).
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "k": _KIND, "v": new_version, "c": _NEW_CONTENT},
    )
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _NEW_CONTENT, "v": new_version, "tid": template_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = :k"
        ),
        {"k": _KIND},
    ).first()
    if row is None:
        return
    template_id, current_content, current_version = row

    if current_content != _NEW_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match _NEW_CONTENT; "
            "downgrade cannot proceed. Resolve manually before "
            "re-running."
        )

    prior_version = bind.execute(
        sa.text(
            "SELECT version FROM prompt_template_versions "
            "WHERE template_id = :tid AND content = :c "
            "ORDER BY version DESC LIMIT 1"
        ),
        {"tid": template_id, "c": _PRIOR_CONTENT},
    ).scalar()
    if prior_version is None:
        raise RuntimeError(
            f"{_KIND}: prior content missing from "
            "prompt_template_versions; downgrade cannot restore. "
            "Resolve manually."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id},
    )
    # Delete only the v2 archive row. The v1 archive row written by
    # upgrade() at `old_version` is intentionally preserved — it's
    # the historical record /admin/prompts version-history revert
    # looks up to restore v1. Established convention (matches
    # 0075/0076's downgrade).
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
