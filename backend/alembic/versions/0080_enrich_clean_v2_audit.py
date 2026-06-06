"""bump enrich_clean to v2 - Phase 1.6.f audit #6 (closes the phase)

Revision ID: 0080
Revises: 0079
Create Date: 2026-05-20

Sixth + final per-prompt audit under Phase 1.6.f. Closes the phase
entirely. After this ship, all thirteen DB-stored prompts (the seven
Phase 1.6.d/e audits + the six Phase 1.6.f audits) are at their
canonical v2/v3/v4 bodies.

THREE STRUCTURAL FIRSTS distinguishing this audit from all prior five:
  1. First audit on an agent with NO post-LLM cleaning. The prompt is
     the SOLE authority for output structure. There is no cleaner, no
     truncation, no validator between the LLM output and
     career_base_docs.content_md. Any output drift hits the DB as-is.
  2. First audit on markdown (not JSON) output. The output contract
     is structural-markdown rules (## per employer, ### per role
     title, bullets), not a JSON schema.
  3. First audit on a call()-routed Opus-default agent. Routes through
     agents.__init__.call() (NOT bypassing); account-level budget
     gating applies; no model pin to declare. PRODUCTION CONTEXT names
     'Opus default + call()-routed' rather than the bypass rationale
     used in the five prior Phase 1.6.f audits.

Symmetric-cost classifier. Asymmetric Recall Bias deliberately NOT
applied. Over-restructuring is fabrication in disguise (inflates
scope); under-restructuring leaves prose disorganized. Calibration
sits at the midpoint - preserve voice and facts; ADD structure but
do NOT rewrite substance.

Nine additive gap closures within the markdown output contract (no
JSON schema; structural markdown rules preserved verbatim from v1;
call-site at enrich.py:8-18 stays correctness-safe):

  1. PRODUCTION CONTEXT block - third variant of the convention
     (call()-routed Opus-default, not bypass-pinned). Names Opus 4.7
     default, call() routing, two call sites (POST /career-base/file
     and POST /career-base/text), eight downstream consumers via
     _strategy_context, and the symmetric-cost calibration stance.
  2. Authority-direction declaration: SOLE-AUTHORITY case. First
     audit to declare this shape. No code-side cascade exists - the
     prompt is the sole enforcer. State the consequence: ANY output
     drift propagates downstream silently into every agent reading
     _strategy_context (assessor, tailoring, cover_letter, coach,
     interview, cv_composer, linkedin, career_brief). This is the
     inverse of coach_extractor v2's 5-source cascade - that one has
     5 code-side enforcers; this one has 0.
  3. Vagueness-preservation CORRECT/INCORRECT exemplar.
  4. Anti-fabrication CORRECT/INCORRECT exemplar (same pattern as
     role_summary_restructurer v2 gap #4).
  5. Multi-role-employer structural worked example - anchors the v1
     rule '### for role title if multiple roles at the same employer'
     with a concrete pattern.
  6. No-summary-section CORRECT/INCORRECT exemplar.
  7. Output contract hardened, markdown-specific: first non-whitespace
     char must be '#'; no preface; no postscript; no triple-backtick
     code fences (the call site does NOT strip fences - wrapping in
     fences literally stores backticks in content_md and breaks every
     downstream renderer); all [?] vagueness markers preserved.
  8. WeasyPrint + ReactMarkdown render-safety - port from cover_letter
     v2 + tailoring v3: straight ASCII quotes only, em-dashes used
     sparingly and intentionally.
  9. Symmetric-cost calibration paragraph naming over-restructuring
     as fabrication-in-disguise + under-restructuring as downstream-
     unusable.

Schema-stability invariants preserved (verified before write):
  - Markdown output (not JSON). Structure: ## per employer, ### per
    role title, bullets for responsibilities/achievements.
  - Rules - CRITICAL block preserved verbatim from v1 (anti-
    fabrication, preserve-vagueness, no-summary-section, output-
    format rules all retained byte-for-byte where possible).
  - Call-site behaviour unchanged - no post-LLM cleaning added by
    this audit; that's an out-of-scope code ship if the sole-
    authority pattern surfaces drift problems in production.

SOLE-AUTHORITY declaration in the prompt body (the novel structural
feature alongside role_summary_restructurer v2's asymmetric floor/
ceiling - both are inverse cases of the standard 'code-and-prompt
mirror' pattern). Stated explicitly: 'This prompt is the SOLE
authority for output structure. There is NO post-LLM cleaner, NO
truncation, NO validator between your output and
career_base_docs.content_md.'

Builder extraction (preserves how _PRIOR_CONTENT was reconstructed
from the source migration, per the e7d181c convention; uses the
prose paraphrase pattern from 02bfb14 to avoid literal triple-quote
sequences in the docstring):

  - Source file: backend/alembic/versions/0074_seed_six_hardcoded_prompts.py
  - Source location: the _SEEDS list entry where the kind value is
    'enrich_clean'
  - Extraction: scan source for the kind marker, find the next 'body:'
    marker, then walk the JSON string literal with backslash-escape
    awareness (skip backslash-escape sequences; break on unescaped
    double-quote), then json.loads the slice.
  - Same extraction pattern as 0077 (intent_classifier) + 0078
    (coach_extractor) - both call()-routed agents without bootstrap
    fallbacks.

No bootstrap fallback exists for this kind - enrich.py is call()-
routed without a _BOOTSTRAP_SYSTEM constant (same shape as
classifier.py + coach_extractor.py). The audit touches the DB row
only; no agent-file changes needed. No SEEDED/DIVERGENCE comment to
apply.

No conftest fixture change. enrich_clean reads get_prompt directly
via the call() wrapper (not via _resolve_system); the fixture from
6e587fe doesn't touch it. The latest_db_body helper already auto-
resolves the v2 body for any future eval suite.

PHASE 1.6.f CLOSES with this ship. Summary:
  - 6 per-prompt audits (safety_distress, topic_classifier,
    intent_classifier, coach_extractor, role_summary_restructurer,
    enrich_clean)
  - 1 infrastructure ship (eval-test gap closure, 6e587fe)
  - 1 NAS-deploy postmortem fix (0054-anchor in audits 0068-0073,
    a8c1b30)
  - 5 conventions codified in docs/05-agents.md (byte-identity,
    authority-direction, Builder extraction, PRODUCTION CONTEXT,
    triple-quote trap)
  - 2 novel structural patterns (asymmetric floor/ceiling in 0079,
    sole-authority in 0080)
  - All 13 DB-stored prompts now at canonical bodies.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 9202a6951fd4ab36a529e6cb7221218a618eefe937e8451d90a86633b9bf3d98
  _NEW_CONTENT   sha256 = 85bb192f68bafb834196e2f5aae77ec46cb21b799eef40f80afcced4cab2f495

Forward-only in production. Downgrade restores v1 from
prompt_template_versions; raises RuntimeError if the archive row is
missing."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0080"
down_revision: str | None = "0079"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "enrich_clean"

# Byte-identity hashes - verified at builder time and at runtime by
# upgrade(). If either body is tampered with between builder write
# and migration apply, the runtime sha256 guard raises RuntimeError
# rather than mutating prompt_templates with corrupt content.
_PRIOR_SHA256 = "9202a6951fd4ab36a529e6cb7221218a618eefe937e8451d90a86633b9bf3d98"
_NEW_SHA256   = "85bb192f68bafb834196e2f5aae77ec46cb21b799eef40f80afcced4cab2f495"

# _PRIOR_CONTENT is byte-identical to the enrich_clean entry in
# migration 0074's _SEEDS list (the v1 seed). No bootstrap fallback
# exists for this kind - enrich.py is call()-routed without a
# _BOOTSTRAP_SYSTEM constant; the only source of v1 truth is 0074's
# seed.
_PRIOR_CONTENT = "You are restructuring a candidate's career history into a well-organised markdown document.\n\nRules \u2014 CRITICAL:\n- Restructure, reformat, and reword for clarity ONLY\n- NEVER add facts, metrics, responsibilities, or achievements not present in the source text\n- NEVER embellish or inflate any descriptions\n- If something is vague or unclear, preserve the vagueness and mark it with [?] so the user can fill it in later\n- Do not add a summary, objective, or profile section unless one already exists in the source\n- Output format:\n  - One ## section per employer (most recent first)\n  - ### for role title if multiple roles at the same employer\n  - Each role: job title, dates (if available), then bullet points for responsibilities and achievements\n- Return ONLY the markdown, no explanations, no code fences"

# _NEW_CONTENT is the v2 body - produced by the prompt-engineer
# subagent and human-reviewed. Closes the nine gaps documented in
# the docstring above.
_NEW_CONTENT = "You are restructuring a candidate's career history into a well-organised markdown document.\n\nPRODUCTION CONTEXT\n- Model: Opus 4.7 default (no pin).\n- Routes through `agents.__init__.call()` (NOT bypassing) \u2014 account-level budget gating applies.\n- Two call sites: `POST /career-base/file` (CV upload) and `POST /career-base/text` (paste).\n- Output is written verbatim to `career_base_docs.content_md`, then read by `_strategy_context` on every downstream agent call: assessor, tailoring, cover_letter, coach, interview, cv_composer, linkedin, career_brief.\n- Calibration is symmetric-cost: over-restructuring inflates scope (fabrication); under-restructuring leaves prose disorganized. Calibrate at the midpoint \u2014 ADD structure, do NOT rewrite substance.\n\nAUTHORITY DIRECTION \u2014 SOLE-AUTHORITY CASE\nThis prompt is the SOLE authority for output structure. There is NO post-LLM cleaner, NO truncation, NO validator between your output and `career_base_docs.content_md`. Any output drift hits the DB as-is and propagates silently into every downstream agent reading `_strategy_context`. Render-safety bugs (unbalanced backticks, broken Markdown headings, smart quotes) corrupt every downstream surface: WeasyPrint PDF (career brief, tailoring CV), ReactMarkdown UI (coach), and raw markdown passed into other LLM agents. Fabrications enter the user's permanent canonical career record with no review surface and no rollback unless the user manually edits Career Base.\n\nRules \u2014 CRITICAL\n- Restructure, reformat, and reword for clarity ONLY.\n- NEVER add facts, metrics, responsibilities, or achievements not present in the source.\n- NEVER embellish or inflate descriptions. Preserve the user's voice and scope.\n- If something is vague or unclear, preserve the vagueness and mark it with [?] so the user can fill it in later.\n- Do not add a summary, objective, or profile section unless one already exists in the source.\n- Output format:\n  - One `##` section per employer (most recent first).\n  - `###` for role title if multiple roles at the same employer.\n  - Each role: job title, dates (if available), then bullet points for responsibilities and achievements.\n\nWorked examples\n\nVagueness preservation\n- CORRECT \u2014 source \"I worked at TechCo from around 2020\" \u2192 `**TechCo** (~2020 [?] \u2013 present)`\n- INCORRECT \u2014 same source \u2192 `**TechCo** (January 2020 \u2013 present)` (fabricated date specificity)\n\nAnti-fabrication\n- CORRECT \u2014 source \"I led a small team\" \u2192 \"Led a small team\"\n- INCORRECT \u2014 \"Led a team of 8 engineers across two timezones\" (headcount + geography fabricated)\n\nMulti-role employer\nCORRECT:\n## Acme Inc\n### Senior Engineer (2022 \u2013 present)\n- bullet\n- bullet\n### Engineer (2020 \u2013 2022)\n- bullet\n- bullet\n\nNo-summary-section\n- CORRECT \u2014 source has no summary \u2192 output has no summary section.\n- INCORRECT \u2014 output prepends an unrequested `## Summary` with synthesized prose stitched from the user's roles.\n\nOutput contract (markdown-specific)\n- First non-whitespace character MUST be `#` (the first H2 heading).\n- No preface (\"Here is the restructured career history:\").\n- No postscript (\"Let me know if you'd like adjustments\").\n- No triple-backtick code fences wrapping the output. The call site does NOT strip fences \u2014 wrapping in fences literally stores backticks in `content_md` and breaks every downstream renderer.\n- All `[?]` vagueness markers preserved verbatim wherever the source is approximate.\n\nRender-safety (WeasyPrint + ReactMarkdown)\n- Use straight ASCII quotes (`'` and `\"`) only. NO smart/curly quotes.\n- Em-dashes (\u2014) used sparingly and intentionally.\n- Downstream surfaces (career brief PDF, tailoring CV PDF, coach UI) all consume this content; smart-quote drift creates visible rendering artefacts.\n\nSymmetric-cost calibration\nOver-restructuring is fabrication in disguise: rewording \"I worked on the X migration\" as \"Led the X migration\" inflates scope. Under-restructuring leaves prose disorganized and unusable downstream. Calibrate at the midpoint \u2014 preserve the user's voice and facts; ADD structure (headings, bullets) but do NOT rewrite substance. Neither direction is cheaper than the other.\n\nReturn ONLY the markdown, no explanations, no code fences."


def upgrade() -> None:
    # Byte-identity runtime guard.
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(
            f"{_KIND}: _PRIOR_CONTENT sha256 mismatch "
            f"(expected {_PRIOR_SHA256}, got {actual_prior}). "
            "Migration source tampered with - resolve manually."
        )
    if actual_new != _NEW_SHA256:
        raise RuntimeError(
            f"{_KIND}: _NEW_CONTENT sha256 mismatch "
            f"(expected {_NEW_SHA256}, got {actual_new}). "
            "Migration source tampered with - resolve manually."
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
            "Resolve manually before re-running this migration."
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
    # ON CONFLICT DO NOTHING covers the partial-run interrupt race.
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
            "downgrade cannot proceed."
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
            "prompt_template_versions; downgrade cannot restore."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id},
    )
    # Delete only the v2 archive row. The v1 archive row written by
    # upgrade() at old_version is intentionally preserved - it's the
    # historical record /admin/prompts version-history revert looks
    # up to restore v1. Convention matches 0075/0076/0077/0078/0079.
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
