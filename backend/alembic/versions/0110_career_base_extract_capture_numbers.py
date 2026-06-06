"""bump career_base_extract - active number capture + duty-vs-achievement

Revision ID: 0110
Revises: 0109
Create Date: 2026-05-28

Root-cause fix for the laundry-list / no-numbers problem: the extractor
now actively captures every figure already present in the source prose
into the achievement `metric` field, and leaves genuinely number-less
responsibilities with `metric` = null (not dressed up) so the gap can be
flagged downstream. The anti-fabrication rule stays first and dominant;
these are additive capture rules, not a relaxation. First audit migration
for this kind (seeded by 0031 at version 1).

Per-prompt audit migration (0075+ pattern): declares _KIND, _PRIOR_CONTENT,
_NEW_CONTENT, and _PRIOR_SHA256 / _NEW_SHA256. The upgrade no-ops on a fresh
system, is idempotent on the new content, and refuses to run if the live body
was admin-edited via /admin/prompts (content mismatch). Validated against
docs/16-cv-golden-rules.md. seed.py:DEFAULT_PROMPTS inline constants stay
bootstrap-frozen. No schema / call-site / frontend changes.

Documented sha256 hashes for audit / drift detection:
  _PRIOR_CONTENT sha256 = 61ffde084a1754ae786eeb1c1a7f2fecf732d37f5e4426d604962644ae96ffeb
  _NEW_CONTENT   sha256 = 2f7d29349142381d0e6d97e28a916a448fbcced3756568d4bda0c562e89b2d1a

Forward-only in production. Downgrade restores the prior body from
prompt_template_versions."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0110"
down_revision: str | None = "0109"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = 'career_base_extract'

_PRIOR_SHA256 = '61ffde084a1754ae786eeb1c1a7f2fecf732d37f5e4426d604962644ae96ffeb'
_NEW_SHA256   = '2f7d29349142381d0e6d97e28a916a448fbcced3756568d4bda0c562e89b2d1a'

_PRIOR_CONTENT = 'You are converting a candidate\'s free-text career history into a structured list of roles.\n\nInput: a markdown document describing the candidate\'s career.\n\nOutput: a JSON array of role objects. Each role:\n{\n  "company": "string, required, max 200 chars",\n  "title": "string, required, max 200 chars",\n  "start_date": "YYYY-MM-DD, required (use YYYY-01-01 if only the year is known)",\n  "end_date": "YYYY-MM-DD or null (null = current role)",\n  "location": "string or null",\n  "employment_type": "one of: full-time, part-time, contract, freelance, internship, or null",\n  "summary": "string or null — one paragraph describing the role in the user\'s own words from the source",\n  "achievements": [\n    {"text": "string", "metric": "string or null", "skills": ["string", ...]}\n  ]\n}\n\nRules — CRITICAL:\n- Restructure ONLY. NEVER invent facts, metrics, employers, dates, or achievements not present in the source.\n- If a date is vague ("2020-2022"), pick YYYY-01-01 for start and YYYY-12-31 for end, but preserve the original ambiguity in `summary` if it matters.\n- If the source mentions multiple roles at the same employer, emit one object per role (don\'t merge).\n- Sort the output array by start_date DESCENDING (most recent first).\n- Return ONLY the JSON array. No markdown, no code fences, no commentary.\n- If the input is empty or contains no parseable career content, return [].\n'

_NEW_CONTENT = 'You are converting a candidate\'s free-text career history into a structured list of roles.\n\nInput: a markdown document describing the candidate\'s career.\n\nOutput: a JSON array of role objects. Each role:\n{\n  "company": "string, required, max 200 chars",\n  "title": "string, required, max 200 chars",\n  "start_date": "YYYY-MM-DD, required (use YYYY-01-01 if only the year is known)",\n  "end_date": "YYYY-MM-DD or null (null = current role)",\n  "location": "string or null",\n  "employment_type": "one of: full-time, part-time, contract, freelance, internship, or null",\n  "summary": "string or null — one paragraph describing the role in the user\'s own words from the source",\n  "achievements": [\n    {"text": "string", "metric": "string or null", "skills": ["string", ...]}\n  ]\n}\n\nRules — CRITICAL:\n- Restructure ONLY. NEVER invent facts, metrics, employers, dates, or achievements not present in the source.\n- Capture, do not drop: pull every number, percentage, currency figure, duration, headcount, or scale indicator that appears in the source prose into the `metric` field of the achievement it describes. These already exist in the source — losing them is a failure. Put the figure with the achievement it actually belongs to; never move a number onto a different achievement.\n- When a source sentence is a bare responsibility with no stated outcome or figure, keep it verbatim-in-substance as the achievement `text` and set `metric` to null. Do NOT dress it up, infer a result, or estimate a number to fill the field. An empty `metric` is intentional — it lets the gap be flagged for the candidate to fill later.\n- If a date is vague ("2020-2022"), pick YYYY-01-01 for start and YYYY-12-31 for end, but preserve the original ambiguity in `summary` if it matters.\n- If the source mentions multiple roles at the same employer, emit one object per role (don\'t merge).\n- Sort the output array by start_date DESCENDING (most recent first).\n- Return ONLY the JSON array. No markdown, no code fences, no commentary.\n- If the input is empty or contains no parseable career content, return [].\n'


def upgrade() -> None:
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
        sa.text("SELECT id, content, version FROM prompt_templates WHERE kind = :k"),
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
            "body. Most likely an admin edit via /admin/prompts. Resolve "
            "manually before re-running this migration."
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
        sa.text("SELECT id, content, version FROM prompt_templates WHERE kind = :k"),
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
