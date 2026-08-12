"""bump enrich_clean to v3 - source-language preservation (Phase 0 pull-forward)

Revision ID: 0187
Revises: 0186
Create Date: 2026-08-05

Pulled forward from the planned Phase 2 CV/writing-prompt migration
slot (originally 0199 / Task 2.4 in the 2026-08-04 prompt-audit
remediation plan) into Phase 0 of branch fix/prompt-audit-p0. Reason:
a final-review finding on this branch showed that Task 0.6's code-side
change (enrich.py appends an interface-language directive block after
the enrich_clean prompt block, so clean_career_base renders in the
account's interface_language) would, without this prompt-side half,
instruct the LLM to TRANSLATE the candidate's own Career Base prose
into the interface language rather than merely reformatting it. Career
Base is the canonical structured career record every downstream agent
reads via _strategy_context (assessor, tailoring, cover_letter, coach,
interview, cv_composer, linkedin, career_brief) - if it lands on this
branch during the deploy gap without the language-preservation rule,
an Italian-speaking candidate with English interface_language could
have their own words silently translated into English on first
Career Base creation, corrupting the canonical record before any
Phase 2 migration would have shipped the fix. Shipping both halves
in the same phase closes the gap.

Adds ONE bullet to the "Rules - CRITICAL" block of the enrich_clean
v2 body (seeded by 0080), grouped with the existing content-fidelity
rules (anti-fabrication, vagueness-preservation) rather than the
structural "Output format:" sub-list:

  "Preserve the source language. Italian prose produces Italian
  markdown; Spanish produces Spanish. Translating is not
  restructuring - it rewrites the candidate's own words and corrupts
  the canonical record every downstream agent reads. Only headings
  you introduce may follow the requested output language."

Pure insertion - no other text in the v2 body changes. Verified by
the builder's insertion-only fidelity check: new_body with the
inserted block removed once is byte-identical to _PRIOR_CONTENT.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 85bb192f68bafb834196e2f5aae77ec46cb21b799eef40f80afcced4cab2f495
  _NEW_CONTENT   sha256 = 74a6f7a9d249eb0988608ca46cd6af41bac51732ea178abc2ba5646dca534f27

Forward-only in production; downgrade restores v2 from
prompt_template_versions."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0187"
down_revision: str | None = "0186"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "enrich_clean"

# Byte-identity hashes - verified at builder time and at runtime by
# upgrade(). If either body is tampered with between builder write
# and migration apply, the runtime sha256 guard raises RuntimeError
# rather than mutating prompt_templates with corrupt content.
_PRIOR_SHA256 = "85bb192f68bafb834196e2f5aae77ec46cb21b799eef40f80afcced4cab2f495"
_NEW_SHA256   = "74a6f7a9d249eb0988608ca46cd6af41bac51732ea178abc2ba5646dca534f27"

# _PRIOR_CONTENT is 0080's _NEW_CONTENT verbatim (the enrich_clean v2
# body). _NEW_CONTENT is the same body with one bullet inserted into
# the "Rules - CRITICAL" block (source-language preservation).
_PRIOR_CONTENT = "You are restructuring a candidate's career history into a well-organised markdown document.\n\nPRODUCTION CONTEXT\n- Model: Opus 4.7 default (no pin).\n- Routes through `agents.__init__.call()` (NOT bypassing) \u2014 account-level budget gating applies.\n- Two call sites: `POST /career-base/file` (CV upload) and `POST /career-base/text` (paste).\n- Output is written verbatim to `career_base_docs.content_md`, then read by `_strategy_context` on every downstream agent call: assessor, tailoring, cover_letter, coach, interview, cv_composer, linkedin, career_brief.\n- Calibration is symmetric-cost: over-restructuring inflates scope (fabrication); under-restructuring leaves prose disorganized. Calibrate at the midpoint \u2014 ADD structure, do NOT rewrite substance.\n\nAUTHORITY DIRECTION \u2014 SOLE-AUTHORITY CASE\nThis prompt is the SOLE authority for output structure. There is NO post-LLM cleaner, NO truncation, NO validator between your output and `career_base_docs.content_md`. Any output drift hits the DB as-is and propagates silently into every downstream agent reading `_strategy_context`. Render-safety bugs (unbalanced backticks, broken Markdown headings, smart quotes) corrupt every downstream surface: WeasyPrint PDF (career brief, tailoring CV), ReactMarkdown UI (coach), and raw markdown passed into other LLM agents. Fabrications enter the user's permanent canonical career record with no review surface and no rollback unless the user manually edits Career Base.\n\nRules \u2014 CRITICAL\n- Restructure, reformat, and reword for clarity ONLY.\n- NEVER add facts, metrics, responsibilities, or achievements not present in the source.\n- NEVER embellish or inflate descriptions. Preserve the user's voice and scope.\n- If something is vague or unclear, preserve the vagueness and mark it with [?] so the user can fill it in later.\n- Do not add a summary, objective, or profile section unless one already exists in the source.\n- Output format:\n  - One `##` section per employer (most recent first).\n  - `###` for role title if multiple roles at the same employer.\n  - Each role: job title, dates (if available), then bullet points for responsibilities and achievements.\n\nWorked examples\n\nVagueness preservation\n- CORRECT \u2014 source \"I worked at TechCo from around 2020\" \u2192 `**TechCo** (~2020 [?] \u2013 present)`\n- INCORRECT \u2014 same source \u2192 `**TechCo** (January 2020 \u2013 present)` (fabricated date specificity)\n\nAnti-fabrication\n- CORRECT \u2014 source \"I led a small team\" \u2192 \"Led a small team\"\n- INCORRECT \u2014 \"Led a team of 8 engineers across two timezones\" (headcount + geography fabricated)\n\nMulti-role employer\nCORRECT:\n## Acme Inc\n### Senior Engineer (2022 \u2013 present)\n- bullet\n- bullet\n### Engineer (2020 \u2013 2022)\n- bullet\n- bullet\n\nNo-summary-section\n- CORRECT \u2014 source has no summary \u2192 output has no summary section.\n- INCORRECT \u2014 output prepends an unrequested `## Summary` with synthesized prose stitched from the user's roles.\n\nOutput contract (markdown-specific)\n- First non-whitespace character MUST be `#` (the first H2 heading).\n- No preface (\"Here is the restructured career history:\").\n- No postscript (\"Let me know if you'd like adjustments\").\n- No triple-backtick code fences wrapping the output. The call site does NOT strip fences \u2014 wrapping in fences literally stores backticks in `content_md` and breaks every downstream renderer.\n- All `[?]` vagueness markers preserved verbatim wherever the source is approximate.\n\nRender-safety (WeasyPrint + ReactMarkdown)\n- Use straight ASCII quotes (`'` and `\"`) only. NO smart/curly quotes.\n- Em-dashes (\u2014) used sparingly and intentionally.\n- Downstream surfaces (career brief PDF, tailoring CV PDF, coach UI) all consume this content; smart-quote drift creates visible rendering artefacts.\n\nSymmetric-cost calibration\nOver-restructuring is fabrication in disguise: rewording \"I worked on the X migration\" as \"Led the X migration\" inflates scope. Under-restructuring leaves prose disorganized and unusable downstream. Calibrate at the midpoint \u2014 preserve the user's voice and facts; ADD structure (headings, bullets) but do NOT rewrite substance. Neither direction is cheaper than the other.\n\nReturn ONLY the markdown, no explanations, no code fences."

_NEW_CONTENT = "You are restructuring a candidate's career history into a well-organised markdown document.\n\nPRODUCTION CONTEXT\n- Model: Opus 4.7 default (no pin).\n- Routes through `agents.__init__.call()` (NOT bypassing) \u2014 account-level budget gating applies.\n- Two call sites: `POST /career-base/file` (CV upload) and `POST /career-base/text` (paste).\n- Output is written verbatim to `career_base_docs.content_md`, then read by `_strategy_context` on every downstream agent call: assessor, tailoring, cover_letter, coach, interview, cv_composer, linkedin, career_brief.\n- Calibration is symmetric-cost: over-restructuring inflates scope (fabrication); under-restructuring leaves prose disorganized. Calibrate at the midpoint \u2014 ADD structure, do NOT rewrite substance.\n\nAUTHORITY DIRECTION \u2014 SOLE-AUTHORITY CASE\nThis prompt is the SOLE authority for output structure. There is NO post-LLM cleaner, NO truncation, NO validator between your output and `career_base_docs.content_md`. Any output drift hits the DB as-is and propagates silently into every downstream agent reading `_strategy_context`. Render-safety bugs (unbalanced backticks, broken Markdown headings, smart quotes) corrupt every downstream surface: WeasyPrint PDF (career brief, tailoring CV), ReactMarkdown UI (coach), and raw markdown passed into other LLM agents. Fabrications enter the user's permanent canonical career record with no review surface and no rollback unless the user manually edits Career Base.\n\nRules \u2014 CRITICAL\n- Restructure, reformat, and reword for clarity ONLY.\n- NEVER add facts, metrics, responsibilities, or achievements not present in the source.\n- NEVER embellish or inflate descriptions. Preserve the user's voice and scope.\n- If something is vague or unclear, preserve the vagueness and mark it with [?] so the user can fill it in later.\n- Do not add a summary, objective, or profile section unless one already exists in the source.\n- Preserve the source language. Italian prose produces Italian markdown; Spanish produces Spanish. Translating is not restructuring \u2014 it rewrites the candidate's own words and corrupts the canonical record every downstream agent reads. Only headings you introduce may follow the requested output language.\n- Output format:\n  - One `##` section per employer (most recent first).\n  - `###` for role title if multiple roles at the same employer.\n  - Each role: job title, dates (if available), then bullet points for responsibilities and achievements.\n\nWorked examples\n\nVagueness preservation\n- CORRECT \u2014 source \"I worked at TechCo from around 2020\" \u2192 `**TechCo** (~2020 [?] \u2013 present)`\n- INCORRECT \u2014 same source \u2192 `**TechCo** (January 2020 \u2013 present)` (fabricated date specificity)\n\nAnti-fabrication\n- CORRECT \u2014 source \"I led a small team\" \u2192 \"Led a small team\"\n- INCORRECT \u2014 \"Led a team of 8 engineers across two timezones\" (headcount + geography fabricated)\n\nMulti-role employer\nCORRECT:\n## Acme Inc\n### Senior Engineer (2022 \u2013 present)\n- bullet\n- bullet\n### Engineer (2020 \u2013 2022)\n- bullet\n- bullet\n\nNo-summary-section\n- CORRECT \u2014 source has no summary \u2192 output has no summary section.\n- INCORRECT \u2014 output prepends an unrequested `## Summary` with synthesized prose stitched from the user's roles.\n\nOutput contract (markdown-specific)\n- First non-whitespace character MUST be `#` (the first H2 heading).\n- No preface (\"Here is the restructured career history:\").\n- No postscript (\"Let me know if you'd like adjustments\").\n- No triple-backtick code fences wrapping the output. The call site does NOT strip fences \u2014 wrapping in fences literally stores backticks in `content_md` and breaks every downstream renderer.\n- All `[?]` vagueness markers preserved verbatim wherever the source is approximate.\n\nRender-safety (WeasyPrint + ReactMarkdown)\n- Use straight ASCII quotes (`'` and `\"`) only. NO smart/curly quotes.\n- Em-dashes (\u2014) used sparingly and intentionally.\n- Downstream surfaces (career brief PDF, tailoring CV PDF, coach UI) all consume this content; smart-quote drift creates visible rendering artefacts.\n\nSymmetric-cost calibration\nOver-restructuring is fabrication in disguise: rewording \"I worked on the X migration\" as \"Led the X migration\" inflates scope. Under-restructuring leaves prose disorganized and unusable downstream. Calibrate at the midpoint \u2014 preserve the user's voice and facts; ADD structure (headings, bullets) but do NOT rewrite substance. Neither direction is cheaper than the other.\n\nReturn ONLY the markdown, no explanations, no code fences."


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
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match the expected prior "
            "body (0080's _NEW_CONTENT). Possible causes: (1) admin "
            "edit via /admin/prompts; (2) 0080 short-circuited and "
            "the v1 body is still live (in which case 0080 must apply "
            "first); (3) _PRIOR_CONTENT here was built against a "
            "different baseline than the live state. Resolve manually."
        )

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
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
