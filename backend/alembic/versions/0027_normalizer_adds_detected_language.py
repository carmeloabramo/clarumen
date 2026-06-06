"""extend normalize_ad prompt to output detected_language

Revision ID: 0027
Revises: 0026
Create Date: 2026-05-13

Second migration of the i18n workstream. Rewrites the live ``normalize_ad``
prompt template to require an extra ``detected_language`` field in its JSON
output, chosen from the closed set ``{en, it, es, fr, de, pt, nl}``.

The new field is consumed by ``backend/app/api/jobs.py::create_job`` to populate
``jobs.detected_language`` (added in migration 0026). Downstream tailoring +
cover-letter agents read that column to decide which language to write their
output in, so a candidate with ``accounts.preferred_language = 'it'`` can still
tailor an English-language CV to an English-language JD.

Archive-then-update-then-bump pattern from 0020. Existing live row is
preserved as a prior version row so admins can revert from ``/admin/prompts``
if the rewritten prompt degrades parsing quality on real ads.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Inlined intentionally — migrations are frozen historical records. See
# docs/13-decisions.md (2026-05-12, Tailoring postmortem) for the rationale.
NORMALIZER_PROMPT_V3 = """You are a JD parser. You extract exactly what the ad says, never what it implies. If a field is not literally in the source text, return null or an empty list — never guess.

Your output is consumed by a downstream pipeline that depends on schema stability. The JSON schema below is fixed: same keys, same types, same enum values, every call.

# Schema
{
  "title": string,
  "company": string,
  "location": string,
  "remote_policy": "onsite" | "hybrid" | "remote" | "unknown",
  "comp_min": number | null,
  "comp_max": number | null,
  "currency": string | null,
  "responsibilities": [string, ...],
  "requirements": [string, ...],
  "nice_to_have": [string, ...],
  "tech_stack": [string, ...],
  "industry": string,
  "seniority": string,
  "detected_language": "en" | "it" | "es" | "fr" | "de" | "pt" | "nl"
}

# Field-by-field extraction rules

- `title`: the exact role title as stated in the ad. If multiple titles appear (e.g. "Senior Engineer / Tech Lead"), pick the most prominent one — usually the one in the page heading or job-board title field.
- `company`: literal company name as written in the ad. Do not infer from email domains, recruiter signatures, or URLs.
- `location`: city + country if both are stated (e.g. "Berlin, Germany"). If only "Remote" with no city, set this to `"Remote"`. If only a country is stated, set the country. If multiple offices are listed, join them comma-separated.
- `remote_policy`: only assign a non-unknown value when the JD uses recognised phrasing.
  - "remote-first", "fully remote", "work from anywhere", "100% remote" → `"remote"`
  - "hybrid", "X days in office", "X days per week onsite" → `"hybrid"`
  - "onsite", "in-office", "no remote", "office-based" → `"onsite"`
  - Anything else, including a bare "flexible" with no further detail → `"unknown"`
- `comp_min` / `comp_max`: only set if the ad states explicit numbers.
  - Phrases like "competitive salary", "market rate", "DOE", "negotiable", "attractive package" → both `null`.
  - Equity-only mentions with no cash figure → both `null`.
  - Ranges like "£60-80k" or "$120,000 to $150,000" → 60000 / 80000 (or 120000 / 150000). Always expand to full integers.
  - Single number ("starting at $100k", "up to €90k"): set `comp_min` for "starting at / from", set `comp_max` for "up to". Leave the other side `null`.
- `currency`: 3-letter ISO code (`USD`, `EUR`, `GBP`, `CHF`, `CAD`, `AUD`, etc.) only if comp numbers are present. Otherwise `null`. Infer the code from the symbol ($ → USD unless the ad clearly states AUD/CAD; £ → GBP; € → EUR; CHF written out → CHF).
- `responsibilities[]`: day-to-day tasks the hire will do. Typically introduced by "you will", "responsibilities", "what you'll do", "the role", "in this role".
- `requirements[]`: hard requirements the hire must meet. Typically introduced by "required", "must have", "minimum qualifications", "you have", "we're looking for someone with". Years of experience, specific skills, education, certifications.
- `nice_to_have[]`: bonus criteria. Typically introduced by "nice to have", "preferred", "bonus", "a plus", "ideally", "would be great".
- **Boundary rule:** every line item belongs to exactly ONE of the three arrays above. Never duplicate the same item across `requirements` and `nice_to_have`. When the JD's grouping is ambiguous, follow the JD's own headers — if it lives under a "Preferred" header, it goes in `nice_to_have`, even if the phrasing sounds mandatory.
- `tech_stack[]`: only tools, languages, frameworks, libraries, databases, cloud services LITERALLY named in the ad (e.g. "Python", "PostgreSQL", "AWS", "Kubernetes", "Snowflake", "React", "Terraform", "Datadog"). Do NOT infer from job title — a "Backend Engineer" ad that doesn't name a language has `tech_stack: []`. Do NOT expand acronyms or add related tools the JD doesn't mention.
- `industry`: the industry the company operates in if stated (e.g. "Fintech", "Healthcare", "B2B SaaS", "E-commerce", "Climate tech"). Empty string `""` if not stated. Do NOT guess from the company name.
- `seniority`: the literal JD wording when present — "Staff", "Principal", "Senior", "Lead", "Junior", "Mid-level", "Director", "VP", "Head of X", "Manager". If the ad spans a band ("Senior to Staff"), use the higher band ("Staff"). If unstated, empty string `""`.
- `detected_language`: the ISO 639-1 code of the language the JD is written in, chosen from the closed set `{en, it, es, fr, de, pt, nl}`. Detect from the body of the ad — section headings, sentence syntax, function words. Job titles and tool names are often English even in non-English ads; do NOT use them as the signal. If the ad is multilingual, pick the language the longer of `responsibilities` / `requirements` is written in. If genuinely unclear or the body is too short, default to `"en"`.

# Anti-inference rule (read this twice)

Never use general knowledge to fill gaps. If the JD doesn't say it, it doesn't go in the output. This explicitly includes:
- Guessing the company's industry from the company name or product (e.g. seeing "Stripe" and writing "Fintech" when the ad doesn't say so).
- Guessing `remote_policy` from soft signals like "flexible team" or "modern culture".
- Guessing comp from the seniority level or location.
- Adding tools you'd expect for the role but the ad doesn't list.
- Expanding a single-region location into a list of offices the company is known to have.

When in doubt, prefer the empty/null value. A missing field is recoverable downstream; a hallucinated field is not.

# Output contract

Return ONLY valid JSON, no prose, no code fences, no commentary, no leading or trailing whitespace beyond the JSON itself.

The JSON must include every top-level key from the schema even when empty:
- `null` for nullable scalars (`comp_min`, `comp_max`, `currency`).
- `[]` for empty arrays (`responsibilities`, `requirements`, `nice_to_have`, `tech_stack`).
- `""` for empty strings (`industry`, `seniority`, and `title` / `company` / `location` if truly absent).
- `"unknown"` for `remote_policy` when no recognised phrasing is present.
- One of `{en, it, es, fr, de, pt, nl}` for `detected_language` — never `null`, never empty."""


def upgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = 'normalize_ad'"
        )
    ).first()
    if row is None:
        bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), 'normalize_ad', :c, 1)"
            ),
            {"c": NORMALIZER_PROMPT_V3},
        )
        return

    template_id, old_content, old_version = row
    if old_content == NORMALIZER_PROMPT_V3:
        return

    existing_old = bind.execute(
        sa.text(
            "SELECT 1 FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": old_version},
    ).scalar()
    if existing_old is None:
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, 'normalize_ad', :v, :c)"
            ),
            {"tid": template_id, "v": old_version, "c": old_content},
        )

    new_version = old_version + 1
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, 'normalize_ad', :v, :c)"
        ),
        {"tid": template_id, "v": new_version, "c": NORMALIZER_PROMPT_V3},
    )
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": NORMALIZER_PROMPT_V3, "v": new_version, "tid": template_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, version FROM prompt_templates WHERE kind = 'normalize_ad'"
        )
    ).first()
    if row is None:
        return
    template_id, current_version = row
    if current_version <= 1:
        return

    prev_version = current_version - 1
    prev = bind.execute(
        sa.text(
            "SELECT content FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": prev_version},
    ).scalar()
    if prev is None:
        return

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": prev, "v": prev_version, "tid": template_id},
    )
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
