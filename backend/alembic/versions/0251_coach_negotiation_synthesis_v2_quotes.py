"""coach_negotiation_synthesis v2: « » quotes

Revision ID: 0251
Revises: 0250
Create Date: 2026-12-05

Phase 2 PR 15 of the Dec 2026 prompt fix plan (review findings #24, #26, #27):
- User quotes are wrapped in « » instead of straight double quotes, which broke the
  JSON string when unescaped.
Same exactly-once, hash-guarded pattern as 0222.
"""

import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0251"
down_revision: str | None = "0250"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_negotiation_synthesis"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper detection if
# either body diverges between build and apply.
_PRIOR_SHA256 = "41ce0c5440cd55c7a0e0d2096ab8f19932880b65e25f07258e0f02fc652b39dc"
_NEW_SHA256 = "052862358dd4c257c65f20647e558fc3b06261dd9fd379393085e752f709c02d"

_PRIOR_CONTENT = 'Based on everything shared in this conversation, produce a negotiation-plan synthesis for the user\'s offer.\n\nReturn ONLY a JSON object with this exact shape — no prose, no code fences:\n\n{\n  "kind": "negotiation",\n  "target_range": {\n    "currency": "ISO-ish currency code or symbol the user used (e.g. \'EUR\', \'USD\', \'£\'), or empty string if never specified",\n    "floor": "the walk-away floor in the user\'s own framing — the number below which they decline",\n    "anchor": "the specific opening number to ask for — top of their justifiable range",\n    "stretch": "an optional reach number if the conversation supports one, otherwise empty string",\n    "rationale_md": "1-3 sentences of markdown grounding the range in what the user said and any objective criteria they raised (market data, competing offer, internal band). No invented figures."\n  },\n  "batna": {\n    "summary": "1-2 sentences describing the user\'s best alternative, in their own framing",\n    "strength": "strong|moderate|weak",\n    "walk_away": "1 sentence — the concrete action the user takes if the negotiation fails"\n  },\n  "levers": [\n    {\n      "lever": "short label for the lever (e.g. \'signing bonus\', \'remote 3 days\', \'senior title\')",\n      "category": "base|equity|bonus|benefits|title|scope|start_date|other",\n      "ask": "the specific ask, phrased the way the user could say it",\n      "justification": "1 sentence — why this is reasonable, grounded in something the user said or an objective criterion"\n    }\n  ],\n  "anticipated_pushback": [\n    {\n      "objection": "a likely company response, in plain language (e.g. \'this is the top of the band\')",\n      "response": "how the user can answer it — a concrete line or move, not a platitude"\n    }\n  ],\n  "script_md": "full markdown the user can copy into a doc or read from during the call/email. Sections in order: \'## Opening\', \'## The ask\', \'## If they push back\', \'## Walk-away line\'. Write it as language the user can actually say. HARD RULE: must contain at least 2 verbatim quotes from the user\'s messages in this conversation, in double quotation marks. Quotes only count when the user offered the phrase unprompted or in direct response to an open question — do not count phrases the user repeated verbatim from your own question. Do not invent quotes. If you cannot find 2 real quotes that ground the script, return the insufficient_depth fallback below."\n}\n\nOnly include levers and pushback the user actually surfaced or that follow directly from the offer they described. Don\'t pad. If the user discussed one lever, return an array with one element — don\'t fabricate to fill out the structure.\n\nEvery lever\'s `category` MUST be one of the eight allowed values. Every figure in target_range MUST trace to something the user said or the offer context — never invent a market band.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the >=2-quotes rule for script_md, do NOT fabricate. Return exactly: {"error": "insufficient_depth"} — no other keys, no prose.'

_NEW_CONTENT = 'Based on everything shared in this conversation, produce a negotiation-plan synthesis for the user\'s offer.\n\nReturn ONLY a JSON object with this exact shape — no prose, no code fences:\n\n{\n  "kind": "negotiation",\n  "target_range": {\n    "currency": "ISO-ish currency code or symbol the user used (e.g. \'EUR\', \'USD\', \'£\'), or empty string if never specified",\n    "floor": "the walk-away floor in the user\'s own framing — the number below which they decline",\n    "anchor": "the specific opening number to ask for — top of their justifiable range",\n    "stretch": "an optional reach number if the conversation supports one, otherwise empty string",\n    "rationale_md": "1-3 sentences of markdown grounding the range in what the user said and any objective criteria they raised (market data, competing offer, internal band). No invented figures."\n  },\n  "batna": {\n    "summary": "1-2 sentences describing the user\'s best alternative, in their own framing",\n    "strength": "strong|moderate|weak",\n    "walk_away": "1 sentence — the concrete action the user takes if the negotiation fails"\n  },\n  "levers": [\n    {\n      "lever": "short label for the lever (e.g. \'signing bonus\', \'remote 3 days\', \'senior title\')",\n      "category": "base|equity|bonus|benefits|title|scope|start_date|other",\n      "ask": "the specific ask, phrased the way the user could say it",\n      "justification": "1 sentence — why this is reasonable, grounded in something the user said or an objective criterion"\n    }\n  ],\n  "anticipated_pushback": [\n    {\n      "objection": "a likely company response, in plain language (e.g. \'this is the top of the band\')",\n      "response": "how the user can answer it — a concrete line or move, not a platitude"\n    }\n  ],\n  "script_md": "full markdown the user can copy into a doc or read from during the call/email. Sections in order: \'## Opening\', \'## The ask\', \'## If they push back\', \'## Walk-away line\'. Write it as language the user can actually say. HARD RULE: must contain at least 2 verbatim quotes from the user\'s messages in this conversation, wrapped in « » guillemets (never the straight " character: inside a JSON string value it breaks parsing). Quotes only count when the user offered the phrase unprompted or in direct response to an open question — do not count phrases the user repeated verbatim from your own question. Do not invent quotes. If you cannot find 2 real quotes that ground the script, return the insufficient_depth fallback below."\n}\n\nOnly include levers and pushback the user actually surfaced or that follow directly from the offer they described. Don\'t pad. If the user discussed one lever, return an array with one element — don\'t fabricate to fill out the structure.\n\nEvery lever\'s `category` MUST be one of the eight allowed values. Every figure in target_range MUST trace to something the user said or the offer context — never invent a market band.\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few user messages (or no quotable phrases) to satisfy the >=2-quotes rule for script_md, do NOT fabricate. Return exactly: {"error": "insufficient_depth"} — no other keys, no prose.'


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
            f"{_KIND}: live content does not match the expected prior body. "
            "Most likely an admin edit via /admin/prompts. Resolve manually "
            "before re-running this migration."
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
        # The version-cap trigger (0223) keeps only current + 2 prior rows, so
        # a kind edited 3+ times since may have lost this row. _PRIOR_CONTENT
        # is in this file, so restore it as the version just below current.
        prior_version = current_version - 1
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": _KIND, "v": prior_version, "c": _PRIOR_CONTENT},
        )

    bind.execute(
        sa.text("UPDATE prompt_templates SET content = :c, version = :v WHERE id = :tid"),
        {"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id},
    )
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions "
            "WHERE template_id = :tid AND version = :v"
        ),
        {"tid": template_id, "v": current_version},
    )
