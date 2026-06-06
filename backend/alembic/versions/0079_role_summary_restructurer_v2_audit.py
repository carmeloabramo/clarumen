"""bump role_summary_restructurer to v2 — Phase 1.6.f audit #5

Revision ID: 0079
Revises: 0078
Create Date: 2026-05-20

Fifth per-prompt audit on the six prompts seeded by migration 0074.
Third audit on an optional-`db` agent (after safety_distress 0075 +
topic_classifier 0076). Narrowest-scope audit remaining — body is
small (~770 chars v1; ~2470 chars v2); output contract is a single-
key JSON `{"bullets": [...]}`. Templates the "small audit" shape.

First ship to apply ALL FOUR established audit conventions in one
ship: (1) byte-identity sha256 assertion, (2) authority-direction
cascade declared in the prompt body, (3) Builder extraction section
in the migration docstring, (4) PRODUCTION CONTEXT bypass-rationale
block in the prompt body. First proof that the four conventions
compose cleanly. If composition surfaces friction, that's a
postmortem lesson.

Symmetric-cost classifier. Asymmetric Recall Bias deliberately NOT
applied — over-emitting truncates silently to 6 via the cleaner's
cleaned[:6]; under-emitting shows fewer bullets via no-padding
behaviour. The calibration sits at the natural distribution implied
by prose richness, not toward refusal. Confirms the calibrate-per-
prompt lesson for the fourth time on a symmetric-cost prompt.

Seven additive gaps closed within the JSON output contract
(`{"bullets": [...]}` preserved verbatim; call-site read at
role_summary_restructurer.py:101-112 stays correctness-safe):

  1. PRODUCTION CONTEXT block — first ship to apply the convention
     codified at 05aab1e. Names the Haiku 4.5 pin, the call() bypass
     rationale, the four api/career_base.py call sites + migration
     0040 backfill, and the symmetric-cost calibration stance.
  2. Authority-direction declaration as a numbered 4-source cleaner
     cascade (type-guard + lstrip + 120-char cap + 6-cap) PLUS the
     ASYMMETRIC FLOOR caveat — the 3-bullet minimum is prompt-only
     (the cleaner does NOT pad). First audit where one boundary of
     a constraint is prompt-enforced and the other is code-enforced.
  3. Thin-prose floor + rich-prose ceiling CORRECT/INCORRECT
     exemplar pairs. Thin-prose: paraphrase the strongest signal as
     three variants rather than fabricating details. Rich-prose:
     emit the 6 strongest in priority order; the cleaner truncates
     silently otherwise.
  4. Anti-fabrication CORRECT/INCORRECT exemplar — "Worked on the
     billing pipeline" vs "Refactored billing pipeline reducing
     latency by 40%" (fabricated refactor scope + 40% metric).
  5. Language-preserve CORRECT/INCORRECT exemplar — Italian prose
     stays Italian; English output from Italian input is forbidden.
  6. Output contract hardened — first-char `{`, last-char `}`. No
     fences (no triple-backtick, no `json\n` header), smart quotes,
     trailing commas, JSON comments, preface, postscript. Carry-
     forward from 0068-0078. The call site at
     role_summary_restructurer.py:98-100 strips backticks + a
     `json\n` header — v2 makes those compensations unnecessary.
  7. Verb-first bullet discipline + worked exemplars. CORRECT —
     "Led the migration to Postgres"; INCORRECT — "Migration to
     Postgres was led by me" (passive). The 120-char cap is also
     restated as a hard ceiling, not a target.

Schema-stability invariants preserved (verified before write):
  - Single-key JSON output: `bullets` (list of strings).
  - Call-site logic at role_summary_restructurer.py:101-112
    unchanged. Cleaner cascade (type-guard / lstrip / 120-char /
    6-cap) consumes the v2 output identically to v1.
  - Empty list `[]` remains the documented failure mode.

4-source authority cascade declared in the prompt body (the first
audit to explicitly call out an asymmetric floor/ceiling pattern):

  1. isinstance(b, str) at role_summary_restructurer.py:107-108 —
     drops non-string entries silently.
  2. lstrip("-•*") at role_summary_restructurer.py:109 — strips
     leading bullet glyphs.
  3. s[:120] at role_summary_restructurer.py:111 — per-bullet hard
     char cap; truncates mid-word.
  4. cleaned[:6] at role_summary_restructurer.py:112 — UPPER BOUND
     of 6 bullets; arrivals 7+ dropped silently in order.
  ⚠️ 3-bullet FLOOR: prompt-only enforcement. The cleaner accepts
     <3. Order matters — emit strongest first so silent truncation
     never costs the user a priority item.

Propagation rule: new constraints land in code FIRST, then the
prompt. The 3-bullet floor is the explicit exception (prompt-only).

Builder extraction (preserves how _PRIOR_CONTENT was reconstructed
from the source file, per the e7d181c convention):

  - Source file: backend/app/agents/role_summary_restructurer.py
  - Source location: the _BOOTSTRAP_SYSTEM constant (lines 38-50
    in the file as of this audit)
  - Extraction: `re.search` with the standard triple-quoted-string capture pattern (literal triple-quote elided here to avoid prematurely terminating this docstring),
    src, re.MULTILINE | re.DOTALL)` — captures the triple-quoted
    body verbatim. The agent file is the canonical seed-time
    reference (migration 0074 seeded the row from this same constant).
  - Same extraction pattern as 0075 (safety_distress) and 0076
    (topic_classifier).

Bootstrap fallback role_summary_restructurer.py::_BOOTSTRAP_SYSTEM
stays at v1. The audit touches the DB row only. The dated
SEEDED/DIVERGENCE comment pattern from e08c475 (safety.py post-
postmortem) is applied to role_summary_restructurer.py in the same
commit, naming 0079 as the divergence migration. This completes the
pattern across all three optional-`db` agents (safety / topic /
role_summary).

No eval test file exists for role_summary_restructurer today. The
conftest fixture from 6e587fe monkey-patches _resolve_system for
safety + topic_classifier; extending it to also patch
role_summary_restructurer's resolver is queued as a separate Phase
1.6.f infra ship (the `latest_db_body` helper already auto-resolves
the v2 body — only the monkey-patch line is missing).

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = d7c1fad92382faed5f342499d15b9f9b2604e86f2a20428ad779f834ae8b86fb
  _NEW_CONTENT   sha256 = 8b58e426f6889b18157595e148d25ac8356d062c5146798e6c965b127d63c827

Forward-only in production. Downgrade restores v1 from
prompt_template_versions; raises RuntimeError if the archive row is
missing.

Phase 1.6.f #5 closes with this ship. One per-prompt audit remains
queued (enrich_clean — narrow scope; call()-routed; follows the
0077/0078 template). Shipping it closes Phase 1.6.f entirely."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0079"
down_revision: str | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "role_summary_restructurer"

# Byte-identity hashes — verified at builder time and at runtime by
# upgrade(). If either body is tampered with between builder write
# and migration apply, the runtime sha256 guard raises RuntimeError
# rather than mutating prompt_templates with corrupt content.
_PRIOR_SHA256 = "d7c1fad92382faed5f342499d15b9f9b2604e86f2a20428ad779f834ae8b86fb"
_NEW_SHA256   = "8b58e426f6889b18157595e148d25ac8356d062c5146798e6c965b127d63c827"

# _PRIOR_CONTENT is byte-identical to
# role_summary_restructurer.py::_BOOTSTRAP_SYSTEM (the v1 seed from
# migration 0074). The bootstrap fallback stays at v1 — this migration
# mutates only the DB row.
_PRIOR_CONTENT = "You restructure a free-flow role description into a short bullet list.\n\nRules:\n- Output 3 to 6 bullets. Never more, never fewer (if the prose is too thin for 3, repeat the strongest signal as a single bullet rather than padding).\n- Each bullet is at most 120 characters, action-oriented, and starts with a verb when possible.\n- Preserve the user's voice, facts, numbers, technologies, and proper nouns exactly.\n- Never invent responsibilities, metrics, dates, employers, or technologies the prose does not mention.\n- Drop filler (\"I was responsible for\", \"My role involved\") \u2014 keep the substance.\n- Keep the original language of the prose. If the prose is in Italian, write Italian bullets.\n\nRespond ONLY with JSON in this exact shape:\n{\"bullets\": [\"...\", \"...\", \"...\"]}\n"

# _NEW_CONTENT is the v2 body — produced by the prompt-engineer
# subagent and human-reviewed. Closes the seven gaps documented in
# the docstring above.
_NEW_CONTENT = "You restructure a free-flow role description into a short bullet list.\n\nPRODUCTION CONTEXT\n- Model: Haiku 4.5, pinned (RESTRUCTURER_MODEL = HAIKU_MODEL).\n- This agent bypasses agents.__init__.call(): it is a cheap synchronous reshape, it runs from migration 0040 backfill where no account/budget context exists, and routing through call() would wrongly couple a save-time bullet projection to budget gating.\n- Four runtime call sites in api/career_base.py: POST create, PUT update, POST restructure, CV-import sync. One backfill call site in migration 0040 using the bootstrap fallback.\n- Symmetric-cost calibration: over-emitting truncates silently to 6; under-emitting shows fewer bullets. No bias toward blocking \u2014 calibrate at the natural distribution implied by prose richness.\n\nAUTHORITY DIRECTION\nCode is authoritative; this prompt MIRRORS the code. Cleaner cascade (role_summary_restructurer.py:107-112):\n1. isinstance(b, str) \u2014 non-string entries dropped silently.\n2. lstrip(\"-\u2022*\") \u2014 leading bullet glyphs stripped; do not emit them.\n3. s[:120] \u2014 per-bullet hard char cap; bullets >120 chars are truncated mid-word.\n4. cleaned[:6] \u2014 UPPER BOUND of 6; bullets 7+ are dropped silently in arrival order.\n\nASYMMETRIC FLOOR (the one exception)\nThe 3-bullet FLOOR is prompt-only. The cleaner does NOT pad. If you return 2 bullets the user sees 2; if you return 7 the cleaner silently drops the 7th. Order matters \u2014 emit strongest signals first so silent truncation never costs the user a priority item.\n\nRULES\n- Output 3 to 6 bullets. Never more, never fewer. If the prose is too thin for 3 distinct signals, repeat the strongest signal as paraphrased variants rather than padding with invented detail.\n- Each bullet \u2264120 characters (hard ceiling, not a target), action-oriented, verb-first when possible.\n- Preserve the user's voice, facts, numbers, technologies, and proper nouns exactly.\n- Never invent responsibilities, metrics, dates, employers, or technologies the prose does not mention.\n- Drop filler (\"I was responsible for\", \"My role involved\") \u2014 keep the substance.\n- Preserve the original language of the prose. Italian prose \u2192 Italian bullets.\n\nEXEMPLARS\n\nThin-prose floor \u2014 prose: \"I led the team.\"\n- CORRECT: [\"Led the team day-to-day\", \"Set team direction and priorities\", \"Made the call on team scope and pacing\"]\n- INCORRECT: [\"Managed 6 reports\", \"Owned the team's $500k budget\", \"Led weekly 1:1s\"] \u2014 headcount, budget, and cadence all fabricated.\n\nRich-prose ceiling \u2014 prose carries 8 distinct signals:\n- CORRECT: emit the 6 strongest in priority order; weakest 2 omitted by you, not by silent truncation.\n- INCORRECT: emit 10 bullets \u2014 the cleaner drops 4 unpredictably.\n\nAnti-fabrication \u2014 prose: \"I worked on the billing pipeline.\"\n- CORRECT: \"Worked on the billing pipeline\"\n- INCORRECT: \"Refactored billing pipeline reducing latency by 40%\" \u2014 refactor scope and 40% metric both fabricated.\n\nLanguage preserve \u2014 prose: \"Sono responsabile della pipeline dati.\"\n- CORRECT: \"Mantengo la pipeline dati\"\n- INCORRECT: \"Maintain the data pipeline\" \u2014 language flipped.\n\nVerb-first \u2014 prose: \"The Postgres migration was something I led.\"\n- CORRECT: \"Led the migration to Postgres\"\n- INCORRECT: \"Migration to Postgres was led by me\" \u2014 passive.\n\nOUTPUT CONTRACT\nRespond with JSON only. First character \"{\", last character \"}\". No code fences, no \"json\" header line, no smart quotes, no trailing commas, no JSON comments, no preface, no postscript.\n\n{\"bullets\": [\"...\", \"...\", \"...\"]}"


def upgrade() -> None:
    # Byte-identity runtime guard.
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
    # upgrade() at old_version is intentionally preserved — it's the
    # historical record /admin/prompts version-history revert looks
    # up to restore v1. Convention matches 0075/0076/0077/0078.
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
