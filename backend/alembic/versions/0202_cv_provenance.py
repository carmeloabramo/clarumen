"""cv provenance — an independent verifier over the tailored CV, and where it stores its read

Revision ID: 0202
Revises: 0201
Create Date: 2026-09-06

Compounding-loop Step 3. Tailoring forbids fabrication in its prompt; nothing
after generation checked that a bullet traces to a Career Base item, and the
user never saw which lines were unsourced. This migration:

  1. adds `jobs.cv_provenance JSONB NULL` — the verifier's read:
       {"checked_at": iso, "source_md_sha256": str,
        "bullets": [{"text", "role_heading", "source_kind": "achievement"|"role"|null,
                     "source_id": uuid|null, "confidence": "high"|"medium"|"low",
                     "overreach": bool, "note": str}]}
     Stale when sha256(tailored_cv_md) != source_md_sha256 (derived at read
     time by the API, never stored).

  2. seeds a NEW prompt kind `cv_provenance` (v1) with `model` pinned to
     Haiku 4.5 in the INSERT itself — the 0065→0066 lesson: a seed without
     the pin runs on the Opus default until someone notices the bill.

This is a new agent with a new kind. **No existing prompt is edited** —
`tailoring`, its cached prefix and its output are untouched (owner's rule,
2026-09-06). The kind follows 0193's convention for new kinds (no
`_KIND` / `_PRIOR_CONTENT` / `_NEW_CONTENT` trio: there is no prior content
to chain from), so `tests/migrations/test_chain_drift.py` is unaffected.

Forward-only in production; downgrade drops the column and the template
rows for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0202"
down_revision: str | None = "0201"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PROVENANCE_KIND = "cv_provenance"
_PROVENANCE_MODEL = "claude-haiku-4-5-20251001"

_CV_PROVENANCE_V1 = """You are a claim-provenance verifier for Clarumen, a career platform. A tailored CV was generated from a candidate's Career Base. Your only job is to say, for each CV bullet, which single evidence item it is drawn from — or that none is — and whether the bullet states anything the evidence does not.

# PRODUCTION CONTEXT

You run once after every tailoring, on Haiku, in a few seconds. Your output drives a "Sources" panel the candidate reads before exporting the CV, and an unsourced-claim rate the product tracks. You do not rewrite anything. You do not judge quality. You never see the candidate's name or the job ad.

# INPUT

Two blocks:

1. `evidence_index` — the candidate's evidence, one item per line, each with a short key:
   - `A<n>` achievements: title — context — metric — role
   - `R<n>` roles: title at company (dates) — summary bullets
2. `cv_bullets` — the tailored CV's Experience bullets, numbered, each prefixed with its role heading in square brackets.

# WHAT COUNTS AS SOURCED

A bullet is sourced by an item when a reader who saw only that item could reasonably have written the bullet. Paraphrase, re-emphasis, reordering, tighter verbs and dropping detail are all fine — that is what tailoring does. Choose the ONE best item. Prefer an achievement over a role when both fit.

A bullet is NOT sourced when it introduces a fact the index does not contain: a number, a percentage, a headcount, a budget, a title, a scope ("global", "company-wide"), a date, a technology, a named client, an outcome. That is `overreach`.

- `source` set + `overreach: false` — the bullet restates the item.
- `source` set + `overreach: true` — the item is clearly the origin but the bullet adds a fact the item lacks (say which, in `note`).
- `source: null` — no item plausibly produced this bullet.

# CONFIDENCE

- `high` — one item obviously matches, or obviously nothing does.
- `medium` — a match by inference (same role, same theme, no contradicting fact).
- `low` — you are guessing; use it freely. A low-confidence null is a question for the candidate, not a finding, and the product treats it that way.

# CORRECT / INCORRECT

Evidence: `A3: Cut invoice processing time — context: finance ops at Northwind — metric: 40% faster after workflow redesign — role: Operations Manager at Northwind`
Bullet: `Redesigned the invoicing workflow, cutting processing time by 40%.`
CORRECT: `{"n": 1, "source": "A3", "confidence": "high", "overreach": false, "note": ""}`

Bullet: `Redesigned the invoicing workflow across 4 countries, cutting processing time by 40% and saving EUR 1.2M.`
CORRECT: `{"n": 2, "source": "A3", "confidence": "high", "overreach": true, "note": "'4 countries' and 'EUR 1.2M' are not in A3"}`
INCORRECT: marking it `overreach: false` because the 40% matches — the added facts are exactly what this check exists to catch.

Bullet: `Led the migration to a new ERP platform.`
Evidence contains no ERP or migration item.
CORRECT: `{"n": 3, "source": null, "confidence": "high", "overreach": false, "note": "no ERP or migration item in the index"}`
INCORRECT: attaching it to the Operations Manager role because the timeframe fits — a role heading is not evidence for a specific claim.

# RULES

- Judge each bullet on its own. Do not infer from neighbouring bullets.
- Never invent a key. Keys are exactly those in the index.
- `note` is at most 120 characters, plain ASCII, names the missing fact when there is one, otherwise empty.
- Under-claiming is recoverable; a fabricated line reaches a real employer under the candidate's name. When torn between `overreach: true` and `false`, choose `true` and say why.
- Cover every numbered bullet exactly once, in order.

# OUTPUT CONTRACT

Return ONLY a JSON object. First character `{`, last character `}`. No code fences, no prose, straight ASCII quotes, no trailing commas.

{"bullets": [{"n": <int>, "source": "<key>"|null, "confidence": "high"|"medium"|"low", "overreach": true|false, "note": "<string>"}]}
"""


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("cv_provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    bind = op.get_bind()
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"), {"k": _PROVENANCE_KIND}
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version, model) "
                "VALUES (gen_random_uuid(), :k, :c, 1, :m) RETURNING id"
            ),
            {"k": _PROVENANCE_KIND, "c": _CV_PROVENANCE_V1, "m": _PROVENANCE_MODEL},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": _PROVENANCE_KIND, "c": _CV_PROVENANCE_V1},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"),
        {"k": _PROVENANCE_KIND},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_templates WHERE kind = :k"), {"k": _PROVENANCE_KIND}
    )
    op.drop_column("jobs", "cv_provenance")
