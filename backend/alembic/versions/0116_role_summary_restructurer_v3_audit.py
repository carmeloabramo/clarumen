"""relax role_summary_restructurer to v3 — Career Base bullet length

Revision ID: 0116
Revises: 0115
Create Date: 2026-05-30

Career Base is the canonical master record, not CV output. The timeline
renders bullets as free-wrapping list items (CareerBase.tsx), so a one-to-
two-line bullet shows in full. The v2 body enforced a 120-char hard ceiling
borrowed from CV discipline; for a role whose prose listed many stakeholders
the model produced a ~175-char bullet that the old 160-char display guard
chopped to "...and executive...", reading like a bug.

v2 -> v3 makes two surgical edits (output contract `{"bullets": [...]}`
unchanged; call-site logic unchanged):
  1. RULES length rule: "<=120 characters (hard ceiling)" -> "one or two
     lines (~200 chars)", keep substance/numbers/proper nouns/enumerated
     stakeholders, prefer a complete bullet over an amputated one.
  2. AUTHORITY DIRECTION cleaner-cascade item 3: mirror the new code
     behaviour — _truncate_bullet caps at 280 (_MAX_BULLET_CHARS) as a
     runaway guard, word-boundary + dangling-connector strip, never mid-word.

Paired with the code change in app/agents/role_summary_restructurer.py
(_MAX_BULLET_CHARS 160 -> 280; _truncate_bullet drops trailing connectors).
No backfill — existing roles refresh on re-save / "Regenerate bullets".

_BOOTSTRAP_SYSTEM stays at v1 (bootstrap-frozen). This migration mutates the
DB row only. Forward-only; downgrade restores v2 from
prompt_template_versions.

  _PRIOR_CONTENT sha256 = 8b58e426f6889b18157595e148d25ac8356d062c5146798e6c965b127d63c827
  _NEW_CONTENT   sha256 = 7c577c7aefd978cbc050a64cfe7d83d0da8f234b1506849d9b3d2099b786ef41
"""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0116"
down_revision: str | None = "0115"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "role_summary_restructurer"

_PRIOR_SHA256 = "8b58e426f6889b18157595e148d25ac8356d062c5146798e6c965b127d63c827"
_NEW_SHA256   = "7c577c7aefd978cbc050a64cfe7d83d0da8f234b1506849d9b3d2099b786ef41"

# _PRIOR_CONTENT is the v2 body (0079's _NEW_CONTENT), byte-identical.
_PRIOR_CONTENT = "You restructure a free-flow role description into a short bullet list.\n\nPRODUCTION CONTEXT\n- Model: Haiku 4.5, pinned (RESTRUCTURER_MODEL = HAIKU_MODEL).\n- This agent bypasses agents.__init__.call(): it is a cheap synchronous reshape, it runs from migration 0040 backfill where no account/budget context exists, and routing through call() would wrongly couple a save-time bullet projection to budget gating.\n- Four runtime call sites in api/career_base.py: POST create, PUT update, POST restructure, CV-import sync. One backfill call site in migration 0040 using the bootstrap fallback.\n- Symmetric-cost calibration: over-emitting truncates silently to 6; under-emitting shows fewer bullets. No bias toward blocking \u2014 calibrate at the natural distribution implied by prose richness.\n\nAUTHORITY DIRECTION\nCode is authoritative; this prompt MIRRORS the code. Cleaner cascade (role_summary_restructurer.py:107-112):\n1. isinstance(b, str) \u2014 non-string entries dropped silently.\n2. lstrip(\"-\u2022*\") \u2014 leading bullet glyphs stripped; do not emit them.\n3. s[:120] \u2014 per-bullet hard char cap; bullets >120 chars are truncated mid-word.\n4. cleaned[:6] \u2014 UPPER BOUND of 6; bullets 7+ are dropped silently in arrival order.\n\nASYMMETRIC FLOOR (the one exception)\nThe 3-bullet FLOOR is prompt-only. The cleaner does NOT pad. If you return 2 bullets the user sees 2; if you return 7 the cleaner silently drops the 7th. Order matters \u2014 emit strongest signals first so silent truncation never costs the user a priority item.\n\nRULES\n- Output 3 to 6 bullets. Never more, never fewer. If the prose is too thin for 3 distinct signals, repeat the strongest signal as paraphrased variants rather than padding with invented detail.\n- Each bullet \u2264120 characters (hard ceiling, not a target), action-oriented, verb-first when possible.\n- Preserve the user's voice, facts, numbers, technologies, and proper nouns exactly.\n- Never invent responsibilities, metrics, dates, employers, or technologies the prose does not mention.\n- Drop filler (\"I was responsible for\", \"My role involved\") \u2014 keep the substance.\n- Preserve the original language of the prose. Italian prose \u2192 Italian bullets.\n\nEXEMPLARS\n\nThin-prose floor \u2014 prose: \"I led the team.\"\n- CORRECT: [\"Led the team day-to-day\", \"Set team direction and priorities\", \"Made the call on team scope and pacing\"]\n- INCORRECT: [\"Managed 6 reports\", \"Owned the team's $500k budget\", \"Led weekly 1:1s\"] \u2014 headcount, budget, and cadence all fabricated.\n\nRich-prose ceiling \u2014 prose carries 8 distinct signals:\n- CORRECT: emit the 6 strongest in priority order; weakest 2 omitted by you, not by silent truncation.\n- INCORRECT: emit 10 bullets \u2014 the cleaner drops 4 unpredictably.\n\nAnti-fabrication \u2014 prose: \"I worked on the billing pipeline.\"\n- CORRECT: \"Worked on the billing pipeline\"\n- INCORRECT: \"Refactored billing pipeline reducing latency by 40%\" \u2014 refactor scope and 40% metric both fabricated.\n\nLanguage preserve \u2014 prose: \"Sono responsabile della pipeline dati.\"\n- CORRECT: \"Mantengo la pipeline dati\"\n- INCORRECT: \"Maintain the data pipeline\" \u2014 language flipped.\n\nVerb-first \u2014 prose: \"The Postgres migration was something I led.\"\n- CORRECT: \"Led the migration to Postgres\"\n- INCORRECT: \"Migration to Postgres was led by me\" \u2014 passive.\n\nOUTPUT CONTRACT\nRespond with JSON only. First character \"{\", last character \"}\". No code fences, no \"json\" header line, no smart quotes, no trailing commas, no JSON comments, no preface, no postscript.\n\n{\"bullets\": [\"...\", \"...\", \"...\"]}"

_NEW_CONTENT = "You restructure a free-flow role description into a short bullet list.\n\nPRODUCTION CONTEXT\n- Model: Haiku 4.5, pinned (RESTRUCTURER_MODEL = HAIKU_MODEL).\n- This agent bypasses agents.__init__.call(): it is a cheap synchronous reshape, it runs from migration 0040 backfill where no account/budget context exists, and routing through call() would wrongly couple a save-time bullet projection to budget gating.\n- Four runtime call sites in api/career_base.py: POST create, PUT update, POST restructure, CV-import sync. One backfill call site in migration 0040 using the bootstrap fallback.\n- Symmetric-cost calibration: over-emitting truncates silently to 6; under-emitting shows fewer bullets. No bias toward blocking \u2014 calibrate at the natural distribution implied by prose richness.\n\nAUTHORITY DIRECTION\nCode is authoritative; this prompt MIRRORS the code. Cleaner cascade (role_summary_restructurer.py:107-112):\n1. isinstance(b, str) \u2014 non-string entries dropped silently.\n2. lstrip(\"-\u2022*\") \u2014 leading bullet glyphs stripped; do not emit them.\n3. _truncate_bullet(s) \u2014 caps each bullet at 280 chars (_MAX_BULLET_CHARS) as a runaway guard only; trims on a word boundary and drops a dangling connector, never mid-word. One-to-two-line bullets pass through untouched.\n4. cleaned[:6] \u2014 UPPER BOUND of 6; bullets 7+ are dropped silently in arrival order.\n\nASYMMETRIC FLOOR (the one exception)\nThe 3-bullet FLOOR is prompt-only. The cleaner does NOT pad. If you return 2 bullets the user sees 2; if you return 7 the cleaner silently drops the 7th. Order matters \u2014 emit strongest signals first so silent truncation never costs the user a priority item.\n\nRULES\n- Output 3 to 6 bullets. Never more, never fewer. If the prose is too thin for 3 distinct signals, repeat the strongest signal as paraphrased variants rather than padding with invented detail.\n- Keep each bullet to one or two lines (roughly 200 characters), action-oriented, verb-first when possible. This is the Career Base master record displayed as wrapping bullets \u2014 prefer a complete bullet over an amputated one. Compress only filler; never drop substance, numbers, proper nouns, or enumerated stakeholders to hit a length.\n- Preserve the user's voice, facts, numbers, technologies, and proper nouns exactly.\n- Never invent responsibilities, metrics, dates, employers, or technologies the prose does not mention.\n- Drop filler (\"I was responsible for\", \"My role involved\") \u2014 keep the substance.\n- Preserve the original language of the prose. Italian prose \u2192 Italian bullets.\n\nEXEMPLARS\n\nThin-prose floor \u2014 prose: \"I led the team.\"\n- CORRECT: [\"Led the team day-to-day\", \"Set team direction and priorities\", \"Made the call on team scope and pacing\"]\n- INCORRECT: [\"Managed 6 reports\", \"Owned the team's $500k budget\", \"Led weekly 1:1s\"] \u2014 headcount, budget, and cadence all fabricated.\n\nRich-prose ceiling \u2014 prose carries 8 distinct signals:\n- CORRECT: emit the 6 strongest in priority order; weakest 2 omitted by you, not by silent truncation.\n- INCORRECT: emit 10 bullets \u2014 the cleaner drops 4 unpredictably.\n\nAnti-fabrication \u2014 prose: \"I worked on the billing pipeline.\"\n- CORRECT: \"Worked on the billing pipeline\"\n- INCORRECT: \"Refactored billing pipeline reducing latency by 40%\" \u2014 refactor scope and 40% metric both fabricated.\n\nLanguage preserve \u2014 prose: \"Sono responsabile della pipeline dati.\"\n- CORRECT: \"Mantengo la pipeline dati\"\n- INCORRECT: \"Maintain the data pipeline\" \u2014 language flipped.\n\nVerb-first \u2014 prose: \"The Postgres migration was something I led.\"\n- CORRECT: \"Led the migration to Postgres\"\n- INCORRECT: \"Migration to Postgres was led by me\" \u2014 passive.\n\nOUTPUT CONTRACT\nRespond with JSON only. First character \"{\", last character \"}\". No code fences, no \"json\" header line, no smart quotes, no trailing commas, no JSON comments, no preface, no postscript.\n\n{\"bullets\": [\"...\", \"...\", \"...\"]}"


def upgrade() -> None:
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
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match the expected prior "
            "body. Most likely an admin edit via /admin/prompts. "
            "Resolve manually before re-running this migration."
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
            "downgrade cannot proceed. Resolve manually before re-running."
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
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
