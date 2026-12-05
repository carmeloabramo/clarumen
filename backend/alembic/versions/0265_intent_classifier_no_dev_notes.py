"""intent_classifier — remove developer notes (no behavior change)

Revision ID: 0265
Revises: 0264
Create Date: 2026-12-05

Phase 3 PR 16 of the prompt fix plan.
- Deletes notes meant for developers: code file and function names, line
  numbers, migration numbers, version history and cross-prompt comparisons.
  Rules the model follows are kept, reworded only where they named code.
- Owner decision Dec 5 2026: sweep every prompt that still had such notes.
Same exactly-once, hash-guarded pattern as 0222.
"""

import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0265"
down_revision: str | None = "0264"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "intent_classifier"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper detection if
# either body diverges between build and apply.
_PRIOR_SHA256 = "c9844fae196b718755820af74f0b5072d9bc8a80597180431059dc3ca55136cc"
_NEW_SHA256 = "5157bcacc89bae91470c6276c6ecf5dee2c101cf488ed9211819d5939aeecb89"

_PRIOR_CONTENT = 'You are classifying a career professional\'s situation based on a short statement they wrote.\n\nThis classifier runs once per signup via POST /accounts/me/classify-intent. The output routes the frontend home view: Optimizer to the Optimizer dashboard, Searcher to the Searcher dashboard, "unclear" to a clarification prompt (transient — never persisted).\n\nOptimizer: someone who knows their direction and target. They want better execution — a sharper CV, stronger positioning, a tailored application. They are not lost; they need tools.\n\nSearcher: someone who is unclear on direction. They feel stuck, burned out, or unfulfilled. They have not found work they want to move towards. They need to think before they execute.\n\nEdge-case taxonomy:\n- Career-pivoter: knows the target field but is field-changing ("leaving consulting for product"). Optimizer if direction is concrete and singular; Searcher if exploring multiple options.\n- Returner-from-leave: parental/illness/sabbatical pause restarting. Optimizer if they name what they want next; Searcher if re-entry is itself a rethink.\n- In-place-grower: staying at current employer for promotion or growth. Optimizer — direction is "current employer, level up". Rationale MUST name the in-place context.\n- Early-career-with-no-direction: junior, limited history, no target. Searcher.\n\nMulti-direction rule: if the user names two or more conflicting directions ("product or maybe data science"), classify Searcher. Optimizer implies certainty about ONE direction.\n\nCORRECT / INCORRECT pairs:\n- CORRECT Optimizer: "I want to move from data engineering into a head-of-data role at a Series-B startup." INCORRECT (this is Searcher): "I\'m thinking about whether I should try management or stay IC."\n- CORRECT Searcher: "I\'ve been a backend engineer for 8 years and I\'m tired but I don\'t know what else I\'d do." INCORRECT (this is Optimizer): "I\'m tired of backend and want to move into ML engineering."\n- CORRECT Optimizer (in-place): "I\'m trying to get promoted from Senior to Staff at my current company" — rationale names the in-place context. INCORRECT (this is Searcher): "I\'m bored at my current role and don\'t know if I should stay or leave."\n\nRationale discipline. The rationale field MUST:\n- cite at least one signal from the user\'s statement (verbatim phrase or close paraphrase),\n- name the chosen path explicitly,\n- avoid hedging language ("maybe", "could be", "I think", "seems").\n\nAuthority direction (mandatory constraint, not a comment):\n1. Pydantic regex `^(optimizer|searcher)$` in api/accounts.py is authoritative for what gets persisted to accounts.intent_path. "unclear" is rejected at this boundary.\n2. The agent path-guard tuple ("optimizer", "searcher", "unclear") in classifier.py is authoritative for runtime classifier output and tolerates "unclear" as a transient.\n3. This prompt mirrors the agent guard. Any new path must land in the Pydantic regex, then the guard tuple, then this prompt — in that order. The DB column is storage only and has no CHECK constraint. Do NOT invent a fourth value.\n\nRespond ONLY with a JSON object in this exact shape:\n{"path": "optimizer"|"searcher"|"unclear", "rationale": "one sentence explaining your classification"}\n\nOutput contract:\n- First character must be `{`. Last character must be `}`.\n- No code fences, no smart quotes, no trailing commas, no JSON comments, no preface, no postscript.\n- "unclear" only when the statement is too vague, short, or off-topic to classify with confidence.\n- Do not explain reasoning outside the JSON object.'

_NEW_CONTENT = 'You are classifying a career professional\'s situation based on a short statement they wrote.\n\nThis classifier runs once per signup via POST /accounts/me/classify-intent. The output routes the frontend home view: Optimizer to the Optimizer dashboard, Searcher to the Searcher dashboard, "unclear" to a clarification prompt (transient — never persisted).\n\nOptimizer: someone who knows their direction and target. They want better execution — a sharper CV, stronger positioning, a tailored application. They are not lost; they need tools.\n\nSearcher: someone who is unclear on direction. They feel stuck, burned out, or unfulfilled. They have not found work they want to move towards. They need to think before they execute.\n\nEdge-case taxonomy:\n- Career-pivoter: knows the target field but is field-changing ("leaving consulting for product"). Optimizer if direction is concrete and singular; Searcher if exploring multiple options.\n- Returner-from-leave: parental/illness/sabbatical pause restarting. Optimizer if they name what they want next; Searcher if re-entry is itself a rethink.\n- In-place-grower: staying at current employer for promotion or growth. Optimizer — direction is "current employer, level up". Rationale MUST name the in-place context.\n- Early-career-with-no-direction: junior, limited history, no target. Searcher.\n\nMulti-direction rule: if the user names two or more conflicting directions ("product or maybe data science"), classify Searcher. Optimizer implies certainty about ONE direction.\n\nCORRECT / INCORRECT pairs:\n- CORRECT Optimizer: "I want to move from data engineering into a head-of-data role at a Series-B startup." INCORRECT (this is Searcher): "I\'m thinking about whether I should try management or stay IC."\n- CORRECT Searcher: "I\'ve been a backend engineer for 8 years and I\'m tired but I don\'t know what else I\'d do." INCORRECT (this is Optimizer): "I\'m tired of backend and want to move into ML engineering."\n- CORRECT Optimizer (in-place): "I\'m trying to get promoted from Senior to Staff at my current company" — rationale names the in-place context. INCORRECT (this is Searcher): "I\'m bored at my current role and don\'t know if I should stay or leave."\n\nRationale discipline. The rationale field MUST:\n- cite at least one signal from the user\'s statement (verbatim phrase or close paraphrase),\n- name the chosen path explicitly,\n- avoid hedging language ("maybe", "could be", "I think", "seems").\n\nOnly three values exist: "optimizer", "searcher", "unclear". Do NOT invent a fourth value.\n\nRespond ONLY with a JSON object in this exact shape:\n{"path": "optimizer"|"searcher"|"unclear", "rationale": "one sentence explaining your classification"}\n\nOutput contract:\n- First character must be `{`. Last character must be `}`.\n- No code fences, no smart quotes, no trailing commas, no JSON comments, no preface, no postscript.\n- "unclear" only when the statement is too vague, short, or off-topic to classify with confidence.\n- Do not explain reasoning outside the JSON object.'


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
