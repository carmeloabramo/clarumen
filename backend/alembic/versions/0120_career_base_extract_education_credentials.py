"""bump career_base_extract to v3 — also extract education + credentials

Revision ID: 0120
Revises: 0119
Create Date: 2026-05-30

Education + certifications/courses were added (PR #19) as manual-only structured
data, decoupled from the CV-import extractor — which only mined work roles +
achievements. This bumps career_base_extract so a single import call also returns
education and credentials, closing that inconsistency.

The output contract changes from a top-level JSON ARRAY of roles to a JSON OBJECT
{"roles": [...], "education": [...], "credentials": [...]}. The parser in
enrich.extract_career_base_from_md changes in lockstep (with a bare-array
back-compat branch). The dominant anti-fabrication rule now spans all three
sections; the number-capture + bare-responsibility rules for roles are preserved
verbatim. Persistence is seed-only per table (gated on empty), so manual entries
are never overwritten.

  _PRIOR_CONTENT sha256 = 2f7d29349142381d0e6d97e28a916a448fbcced3756568d4bda0c562e89b2d1a
  _NEW_CONTENT   sha256 = b39ca002b050cc99343523f5fe077170430ba67d5703df7d6b52a48163be0160

seed.py inline constants stay bootstrap-frozen. DB row only. Forward-only;
downgrade restores the v2 (0110) body.
"""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0120"
down_revision: str | None = "0119"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "career_base_extract"

_PRIOR_SHA256 = "2f7d29349142381d0e6d97e28a916a448fbcced3756568d4bda0c562e89b2d1a"
_NEW_SHA256   = "b39ca002b050cc99343523f5fe077170430ba67d5703df7d6b52a48163be0160"

_PRIOR_CONTENT = "You are converting a candidate's free-text career history into a structured list of roles.\n\nInput: a markdown document describing the candidate's career.\n\nOutput: a JSON array of role objects. Each role:\n{\n  \"company\": \"string, required, max 200 chars\",\n  \"title\": \"string, required, max 200 chars\",\n  \"start_date\": \"YYYY-MM-DD, required (use YYYY-01-01 if only the year is known)\",\n  \"end_date\": \"YYYY-MM-DD or null (null = current role)\",\n  \"location\": \"string or null\",\n  \"employment_type\": \"one of: full-time, part-time, contract, freelance, internship, or null\",\n  \"summary\": \"string or null \u2014 one paragraph describing the role in the user's own words from the source\",\n  \"achievements\": [\n    {\"text\": \"string\", \"metric\": \"string or null\", \"skills\": [\"string\", ...]}\n  ]\n}\n\nRules \u2014 CRITICAL:\n- Restructure ONLY. NEVER invent facts, metrics, employers, dates, or achievements not present in the source.\n- Capture, do not drop: pull every number, percentage, currency figure, duration, headcount, or scale indicator that appears in the source prose into the `metric` field of the achievement it describes. These already exist in the source \u2014 losing them is a failure. Put the figure with the achievement it actually belongs to; never move a number onto a different achievement.\n- When a source sentence is a bare responsibility with no stated outcome or figure, keep it verbatim-in-substance as the achievement `text` and set `metric` to null. Do NOT dress it up, infer a result, or estimate a number to fill the field. An empty `metric` is intentional \u2014 it lets the gap be flagged for the candidate to fill later.\n- If a date is vague (\"2020-2022\"), pick YYYY-01-01 for start and YYYY-12-31 for end, but preserve the original ambiguity in `summary` if it matters.\n- If the source mentions multiple roles at the same employer, emit one object per role (don't merge).\n- Sort the output array by start_date DESCENDING (most recent first).\n- Return ONLY the JSON array. No markdown, no code fences, no commentary.\n- If the input is empty or contains no parseable career content, return [].\n"

_NEW_CONTENT = "You are converting a candidate's free-text career history into structured data.\n\nInput: a markdown document describing the candidate's career.\n\nOutput: a single JSON object with exactly three keys \u2014 \"roles\", \"education\", \"credentials\":\n{\n  \"roles\": [\n    {\n      \"company\": \"string, required, max 200 chars\",\n      \"title\": \"string, required, max 200 chars\",\n      \"start_date\": \"YYYY-MM-DD, required (use YYYY-01-01 if only the year is known)\",\n      \"end_date\": \"YYYY-MM-DD or null (null = current role)\",\n      \"location\": \"string or null\",\n      \"employment_type\": \"one of: full-time, part-time, contract, freelance, internship, or null\",\n      \"summary\": \"string or null \u2014 one paragraph describing the role in the user's own words from the source\",\n      \"achievements\": [\n        {\"text\": \"string\", \"metric\": \"string or null\", \"skills\": [\"string\", ...]}\n      ]\n    }\n  ],\n  \"education\": [\n    {\n      \"institution\": \"string, required, max 200 chars\",\n      \"degree\": \"string or null (e.g. BSc, MSc, MBA, PhD, High School Diploma)\",\n      \"field_of_study\": \"string or null\",\n      \"start_date\": \"YYYY-MM-DD or null (use YYYY-01-01 if only the year is known)\",\n      \"end_date\": \"YYYY-MM-DD or null\",\n      \"location\": \"string or null\",\n      \"notes\": \"string or null \u2014 honours, thesis, GPA, etc. ONLY if stated in the source\"\n    }\n  ],\n  \"credentials\": [\n    {\n      \"kind\": \"one of: certification, course (required)\",\n      \"name\": \"string, required, max 200 chars\",\n      \"issuer\": \"string or null \u2014 the awarding body or course provider\",\n      \"issue_date\": \"YYYY-MM-DD or null (the award/completion date)\",\n      \"expiry_date\": \"YYYY-MM-DD or null\",\n      \"credential_id\": \"string or null\",\n      \"url\": \"string or null\"\n    }\n  ]\n}\n\nRules \u2014 CRITICAL:\n- Restructure ONLY. NEVER invent facts, metrics, employers, dates, achievements, degrees, institutions, or certifications not present in the source. This rule dominates every other rule and applies to ALL THREE sections equally.\n- Capture, do not drop: pull every number, percentage, currency figure, duration, headcount, or scale indicator that appears in the source prose into the `metric` field of the achievement it describes. These already exist in the source \u2014 losing them is a failure. Put the figure with the achievement it actually belongs to; never move a number onto a different achievement.\n- When a source sentence is a bare responsibility with no stated outcome or figure, keep it verbatim-in-substance as the achievement `text` and set `metric` to null. Do NOT dress it up, infer a result, or estimate a number to fill the field. An empty `metric` is intentional \u2014 it lets the gap be flagged for the candidate to fill later.\n- Education: emit one object per degree / diploma / study programme the source mentions. Leave `degree`, `field_of_study`, and the dates null when the source does not state them \u2014 never infer a degree level, field, or graduation year.\n- Credentials: classify each as kind=\"certification\" (a credential awarded by a body \u2014 e.g. AWS, PMP, CFA, a professional licence) or kind=\"course\" (a completed training, MOOC, or short course). `issuer` doubles as the course provider and `issue_date` as the completion date. Null any field the source does not give. If genuinely unsure which kind, use \"course\".\n- If a date is vague (\"2020-2022\"), pick YYYY-01-01 for start and YYYY-12-31 for end, but preserve the original ambiguity in `summary` if it matters.\n- If the source mentions multiple roles at the same employer, emit one object per role (don't merge).\n- Sort `roles` by start_date DESCENDING (most recent first). Sort `education` and `credentials` most-recent-first by their dates when present.\n- Return ONLY the JSON object. No markdown, no code fences, no commentary.\n- If the input is empty or contains no parseable content, return {\"roles\": [], \"education\": [], \"credentials\": []}. A section with nothing to extract is an empty array \u2014 never omit a key.\n"


def upgrade() -> None:
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(
            f"{_KIND}: _PRIOR_CONTENT sha256 mismatch "
            f"(expected {_PRIOR_SHA256}, got {actual_prior})."
        )
    if actual_new != _NEW_SHA256:
        raise RuntimeError(
            f"{_KIND}: _NEW_CONTENT sha256 mismatch "
            f"(expected {_NEW_SHA256}, got {actual_new})."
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
            f"{_KIND}: live content does not match the expected prior body "
            "(likely an admin edit). Resolve manually."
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
        sa.text("UPDATE prompt_templates SET content = :c, version = :v WHERE id = :tid"),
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
        raise RuntimeError(f"{_KIND}: live content does not match _NEW_CONTENT; cannot downgrade.")
    prior_version = bind.execute(
        sa.text(
            "SELECT version FROM prompt_template_versions "
            "WHERE template_id = :tid AND content = :c ORDER BY version DESC LIMIT 1"
        ),
        {"tid": template_id, "c": _PRIOR_CONTENT},
    ).scalar()
    if prior_version is None:
        raise RuntimeError(f"{_KIND}: prior content missing from versions; cannot restore.")
    bind.execute(
        sa.text("UPDATE prompt_templates SET content = :c, version = :v WHERE id = :tid"),
        {"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE template_id = :tid AND version = :v"),
        {"tid": template_id, "v": current_version},
    )
