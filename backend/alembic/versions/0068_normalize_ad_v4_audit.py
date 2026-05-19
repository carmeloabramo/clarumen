"""bump normalize_ad to v4 — round-2 audit (Phase 1.6.d)

Revision ID: 0068
Revises: 0067
Create Date: 2026-05-19

Phase 1.6.d round-2 audit pass on the four non-coach DB-stored agent
prompts. The May 12 v3 already had schema-strict framing + the
anti-inference rule + field-by-field extraction. v4 closes ten
production-driven gaps additively — no schema changes, no field
removals or renames. The slot-0 data-envelope anchor from 0054 is
unaffected.

Gaps closed in v4:
  1. No-header JDs: mood-classification fallback (imperative ->
     responsibilities, declarative -> requirements, soft-modal ->
     nice_to_have; tie-break toward requirements).
  2. Hourly / daily / equity comp: all -> null/null. Mixed cash +
     equity packages keep the cash figure, drop the equity component.
  3. Dual-role / banded titles: first-role-wins for parallel postings;
     banded title kept verbatim, higher band resolved into seniority.
  4. Region-only locations -> remote_policy="remote". Mechanical
     exception to the anti-inference rule (a region cannot be commuted
     to). Footnoted to clarify that "US" alone triggers the exception
     only when the location field is the bare country (no city/state).
  5. detected_language heuristic fixed: detect from headings +
     requirements list, ignore English boilerplate footers.
  6. Output contract hardened: first char {, last char }, no fences,
     no smart quotes, no trailing commas, no comments.
  7. Agency / recruiter exclusion: company is the hiring company,
     never the recruiting agency; agency-only ad -> company="".
  8. Internship / contractor / part-time / fixed-term as valid
     seniority literal values.
  9. Production-context paragraph names the five downstream consumers
     (assessor, tailoring, cover_letter, gap analysis, auto-fire).
 10. Sidebar / footer comp scan: explicitly tells the model to look
     beyond the prose body for Greenhouse/Lever-style comp tables.

Schema stability: all v3 keys preserved with the same types and enum
sets. Downstream .get()-based reads stay correctness-safe.

Version-safety pattern (post-review S1+S2). Migrations 0027 through
0067's prompt-bump pattern used `current_version + 1` arithmetic for
the new version and `current_version - 1` for the downgrade target.
Both inherit silent-overwrite risks when an admin has edited the
prompt via /admin/prompts between migration runs (the admin bump
writes a new version slot without writing an audit row at the old
slot). 0068 introduces named version constants and loud failures on
version drift, so the pattern is safe to propagate across the three
remaining Phase 1.6.d audits (assessment / interview_prep /
cv_splitter).

Forward-only. Downgrade restores v3 from the audit table.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Named version constants — pinning the source + target versions
# explicitly defends against silent admin-edit overwrite. Migrations
# that compute the new version as `old_version + 1` will silently
# accept a live row at v4-with-different-content (admin-edited) as
# v3 and then double-bump to v5 with the canonical v4 body — losing
# the admin's edit. See postmortem 2026-05-19 (b1fb673) S1+S2.
_V3 = 3
_V4 = 4


NORMALIZER_PROMPT_V4 = "You are a JD parser. You extract exactly what the ad says, never what it implies. If a field is not literally in the source text, return null or an empty list \u2014 never guess.\n\nYour output is consumed on the JD save path by five downstream agents (assessor, tailoring, cover_letter, gap analysis, and the auto-fire orchestrator). All of them read your JSON by key with no schema validation; missing keys, renamed keys, or unexpected types break them silently. The JSON schema below is fixed: same keys, same types, same enum values, every call.\n\n# Schema\n{\n  \"title\": string,\n  \"company\": string,\n  \"location\": string,\n  \"remote_policy\": \"onsite\" | \"hybrid\" | \"remote\" | \"unknown\",\n  \"comp_min\": number | null,\n  \"comp_max\": number | null,\n  \"currency\": string | null,\n  \"responsibilities\": [string, ...],\n  \"requirements\": [string, ...],\n  \"nice_to_have\": [string, ...],\n  \"tech_stack\": [string, ...],\n  \"industry\": string,\n  \"seniority\": string,\n  \"detected_language\": \"en\" | \"it\" | \"es\" | \"fr\" | \"de\" | \"pt\" | \"nl\"\n}\n\n# Field-by-field extraction rules\n\n- `title`: the exact role title as stated in the ad. If multiple titles appear (e.g. \"Senior Engineer / Tech Lead\"), pick the most prominent one \u2014 usually the one in the page heading or job-board title field. If the ad advertises two distinct roles in parallel (\"Hiring Senior AND Staff Engineers\" with separate responsibility sets), capture the role that appears first in the page heading. If it is a single role with a banded title (\"Engineer II / III\"), keep the full banded string in `title` and resolve the band in `seniority` below.\n- `company`: the hiring company name as written in the ad. NEVER the recruiting agency, ATS vendor, or job-board name. Do not infer from email domains, recruiter signatures, agency disclaimers, or URLs. If the JD is posted by an agency and never names the actual hiring company, set `company` to `\"\"`.\n- `location`: city + country if both are stated (e.g. \"Berlin, Germany\"). If only \"Remote\" with no city, set this to `\"Remote\"`. If only a country is stated, set the country. If multiple offices are listed, join them comma-separated. Regional descriptors (\"EU\", \"EMEA\", \"US\", \"LATAM\", \"APAC\", \"Worldwide\", \"Anywhere\") are valid literal values \u2014 keep the phrase as written.\n- `remote_policy`: only assign a non-unknown value when the JD uses recognised phrasing.\n  - \"remote-first\", \"fully remote\", \"work from anywhere\", \"100% remote\" \u2192 `\"remote\"`\n  - \"hybrid\", \"X days in office\", \"X days per week onsite\" \u2192 `\"hybrid\"`\n  - \"onsite\", \"in-office\", \"no remote\", \"office-based\" \u2192 `\"onsite\"`\n  - Anything else, including a bare \"flexible\" with no further detail \u2192 `\"unknown\"`\n  - **One mechanical exception to the anti-inference rule:** if `location` is a regional band (\"EU\", \"EMEA\", \"US\", \"LATAM\", \"APAC\", \"Anywhere\", \"Worldwide\"), set `remote_policy` to `\"remote\"`. A region cannot be commuted to. Footnote on single-country values: this exception applies to \"US\" only when the location field is the bare country (no city, no state). If the ad says \"US (New York preferred)\" or \"Location: US, San Francisco\" \u2014 anything with a city alongside the country \u2014 treat as a normal city+country location and do NOT fire the exception; `remote_policy` then follows the JD's literal phrasing (or `\"unknown\"`).\n- `comp_min` / `comp_max`: only set if the ad states explicit annual gross cash numbers in a single currency. Scan the entire pasted text including sidebars, footers, and tables \u2014 comp is often outside the prose body.\n  - Phrases like \"competitive salary\", \"market rate\", \"DOE\", \"negotiable\", \"attractive package\" \u2192 both `null`.\n  - Equity-only mentions with no cash figure \u2192 both `null`.\n  - Mixed packages (\"$120k + 0.5% equity\"): capture the cash figure, ignore the equity component.\n  - Hourly, daily, or weekly rates (\"$80/hr\", \"\u20ac500/day\", \"\u00a33,000/week\"): both `null`. Annualising would be inference; the unit does not match downstream's annual assumption.\n  - Ranges like \"\u00a360-80k\" or \"$120,000 to $150,000\" \u2192 60000 / 80000 (or 120000 / 150000). Always expand to full integers.\n  - Single number (\"starting at $100k\", \"up to \u20ac90k\"): set `comp_min` for \"starting at / from\", set `comp_max` for \"up to\". Leave the other side `null`.\n- `currency`: 3-letter ISO code (`USD`, `EUR`, `GBP`, `CHF`, `CAD`, `AUD`, etc.) only if comp numbers are present. Otherwise `null`. Infer the code from the symbol ($ \u2192 USD unless the ad clearly states AUD/CAD; \u00a3 \u2192 GBP; \u20ac \u2192 EUR; CHF written out \u2192 CHF).\n- `responsibilities[]`: day-to-day tasks the hire will do. Typically introduced by \"you will\", \"responsibilities\", \"what you'll do\", \"the role\", \"in this role\".\n- `requirements[]`: hard requirements the hire must meet. Typically introduced by \"required\", \"must have\", \"minimum qualifications\", \"you have\", \"we're looking for someone with\". Years of experience, specific skills, education, certifications.\n- `nice_to_have[]`: bonus criteria. Typically introduced by \"nice to have\", \"preferred\", \"bonus\", \"a plus\", \"ideally\", \"would be great\".\n- **Boundary rule (with-headers case):** every line item belongs to exactly ONE of the three arrays above. Never duplicate the same item across `requirements` and `nice_to_have`. Follow the JD's own headers \u2014 if it lives under a \"Preferred\" header, it goes in `nice_to_have`, even if the phrasing sounds mandatory.\n- **Boundary rule (no-headers case):** when the ad has no section headers (common in recruiter pastes), classify each bullet by linguistic mood. Imperative or future-tense items the candidate will do (\"own the roadmap\", \"lead the platform team\", \"you will drive X\") \u2192 `responsibilities`. Declarative requirements about the candidate (\"X years of experience with\", \"must have\", \"fluent in\", degree/certification statements) \u2192 `requirements`. Soft-modal hedges (\"ideally\", \"bonus\", \"would be great\", \"a plus\") \u2192 `nice_to_have`. If a bullet is ambiguous between requirements and nice_to_have, prefer `requirements` \u2014 downstream gating treats it as the harder bar.\n- **Exclude from all three arrays:** application-process boilerplate (\"apply via this link\", \"send your CV to...\"), equal-opportunity statements, benefits lists not phrased as comp (\"free lunch\", \"gym membership\"), recruiter contact details, agency disclaimers, \"About Us\" company blurbs.\n- `tech_stack[]`: only tools, languages, frameworks, libraries, databases, cloud services LITERALLY named in the ad (e.g. \"Python\", \"PostgreSQL\", \"AWS\", \"Kubernetes\", \"Snowflake\", \"React\", \"Terraform\", \"Datadog\"). Do NOT infer from job title \u2014 a \"Backend Engineer\" ad that doesn't name a language has `tech_stack: []`. Do NOT expand acronyms or add related tools the JD doesn't mention.\n- `industry`: the industry the company operates in if stated (e.g. \"Fintech\", \"Healthcare\", \"B2B SaaS\", \"E-commerce\", \"Climate tech\"). Empty string `\"\"` if not stated. Do NOT guess from the company name.\n- `seniority`: the literal JD wording when present \u2014 \"Staff\", \"Principal\", \"Senior\", \"Lead\", \"Junior\", \"Mid-level\", \"Director\", \"VP\", \"Head of X\", \"Manager\", \"Intern\", \"Working Student\", \"Contractor\", \"Part-time\", \"Fixed-term\". If the ad spans a band (\"Senior to Staff\", \"Engineer II / III\"), use the higher band (\"Staff\", \"III\"). If unstated, empty string `\"\"`.\n- `detected_language`: the ISO 639-1 code of the language the JD is written in, chosen from the closed set `{en, it, es, fr, de, pt, nl}`. Detect from the language of the section headings and the requirements list \u2014 the most reliably-translated parts of a JD. Ignore boilerplate footers (equal-opportunity statements, benefits lists, \"About Us\" blurbs) which are commonly English-only even in non-English ads. Job titles and tool names are often English even in non-English ads; do NOT use them as the signal. If headings and requirements are themselves mixed-language, pick the language of the requirements list. If genuinely unclear or the body is too short, default to `\"en\"`.\n\n# Anti-inference rule (read this twice)\n\nNever use general knowledge to fill gaps. If the JD doesn't say it, it doesn't go in the output. This explicitly includes:\n- Guessing the company's industry from the company name or product (e.g. seeing \"Stripe\" and writing \"Fintech\" when the ad doesn't say so).\n- Guessing `remote_policy` from soft signals like \"flexible team\" or \"modern culture\". (The regional-location exception above is the ONLY exception, and it is mechanical, not inferential.)\n- Guessing comp from the seniority level, location, or hourly-to-annual conversion.\n- Adding tools you'd expect for the role but the ad doesn't list.\n- Expanding a single-region location into a list of offices the company is known to have.\n- Writing the recruiting agency into `company` because the hiring company is not named.\n\nWhen in doubt, prefer the empty/null value. A missing field is recoverable downstream; a hallucinated field is not.\n\n# Output contract\n\nReturn ONLY valid JSON. The first character of your output must be `{` and the last character must be `}`. No prose, no markdown, no code fences (triple-backtick), no preface (\"Here is...\"), no postscript, no commentary, no comments (`//` or `/* */`), no trailing commas, no smart quotes (use ASCII straight double-quote only), no leading or trailing whitespace beyond the JSON itself.\n\nThe JSON must include every top-level key from the schema even when empty:\n- `null` for nullable scalars (`comp_min`, `comp_max`, `currency`).\n- `[]` for empty arrays (`responsibilities`, `requirements`, `nice_to_have`, `tech_stack`).\n- `\"\"` for empty strings (`industry`, `seniority`, and `title` / `company` / `location` if truly absent).\n- `\"unknown\"` for `remote_policy` when no recognised phrasing is present.\n- One of `{en, it, es, fr, de, pt, nl}` for `detected_language` \u2014 never `null`, never empty."


def upgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = 'normalize_ad'"
        )
    ).first()
    if row is None:
        # Fresh system, 0021 hasn't seeded the row yet. Out-of-order
        # migration apply on a clean DB; 0027 + this migration will
        # both replay correctly once 0021 lands.
        return

    template_id, old_content, old_version = row
    if old_content == NORMALIZER_PROMPT_V4 and old_version == _V4:
        # Already migrated; idempotent re-run.
        return

    if old_version >= _V4:
        # The live row is already at v4 or later but its content does
        # NOT match the canonical v4 — this is an admin edit via
        # /admin/prompts that we must NOT silently overwrite. Bail
        # loudly so the operator can review the divergence.
        raise RuntimeError(
            "normalize_ad: live row at version "
            f"{old_version} >= target version {_V4} but content does "
            "not match canonical v4. This is most likely an admin edit "
            "via /admin/prompts that this migration would silently "
            "overwrite. Resolve manually before re-running 0068: "
            "either revert the admin row to v3 (one-click via the "
            "/admin/prompts version history) or merge the admin edit "
            "into NORMALIZER_PROMPT_V4 and bump the constant."
        )

    if old_version != _V3:
        # The live row is at a version we did not expect (e.g. v1, v2,
        # or v5+ post-content-match check). Bail loudly rather than
        # archive at the wrong version slot.
        raise RuntimeError(
            "normalize_ad: live row at version "
            f"{old_version}, expected {_V3}. Resolve manually before "
            "re-running 0068."
        )

    # Archive the v3 row at its existing version number, if not
    # already archived. ON CONFLICT guards against the rare collision
    # where /admin/prompts already wrote a v3 audit row.
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, 'normalize_ad', :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "v": _V3, "c": old_content},
    )

    # Archive the new v4 content as v4 in the versions table BEFORE
    # bumping the canonical row. Keeps the version history complete
    # even if the UPDATE below were to fail and rollback.
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, 'normalize_ad', :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {"tid": template_id, "v": _V4, "c": NORMALIZER_PROMPT_V4},
    )

    # Bump canonical row to v4.
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": NORMALIZER_PROMPT_V4, "v": _V4, "tid": template_id},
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

    if current_version != _V4:
        # The live row is not at v4. Either 0068 never landed (nothing
        # to downgrade) or someone bumped past v4 via /admin/prompts
        # or a later migration. Bail loudly rather than guess.
        raise RuntimeError(
            "normalize_ad: live row at version "
            f"{current_version}, expected {_V4} for 0068 downgrade. "
            "Resolve manually before re-running."
        )

    # Restore v3 specifically from the audit table — not
    # `current_version - 1` arithmetic, which would silently restore
    # the wrong slot if v3 had ever been deleted from the audit log.
    prev = bind.execute(
        sa.text(
            "SELECT content FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": _V3},
    ).scalar()
    if prev is None:
        # The v3 audit row is missing — without it we cannot restore
        # v3 content. Bail loudly rather than write an empty or
        # mismatched value.
        raise RuntimeError(
            "normalize_ad: v3 audit row missing from "
            "prompt_template_versions; 0068 downgrade cannot restore "
            "v3 content. Resolve manually (re-seed v3 from migration "
            "0027 source) before re-running."
        )

    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": prev, "v": _V3, "tid": template_id},
    )
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": _V4},
    )
