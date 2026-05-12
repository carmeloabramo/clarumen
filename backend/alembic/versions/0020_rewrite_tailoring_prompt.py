"""rewrite tailoring prompt for ATS + keyword density + truthful re-emphasis

Revision ID: 0020
Revises: 0019
Create Date: 2026-05-12

Replaces the original generic 10-line tailoring prompt seeded at install with the
expanded Phase 1.6 rewrite (persona, concrete ATS rules, recruiter 6-second scan,
industry keyword density, explicit truthful re-emphasis technique, quantification
rule, length cap, output contract).

Archives the current live content into prompt_template_versions as the next
version before overwriting the live row, so admins can revert from /admin/prompts
if the rewrite degrades quality.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.services.seed import TAILORING_PROMPT_V2

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, content, version FROM prompt_templates WHERE kind = 'tailoring'"
        )
    ).first()
    if row is None:
        # Fresh DB without the original seed — insert the new content at version 1.
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), 'tailoring', :c, 1) RETURNING id"
            ),
            {"c": TAILORING_PROMPT_V2},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, 'tailoring', 1, :c)"
            ),
            {"tid": template_id, "c": TAILORING_PROMPT_V2},
        )
        return

    template_id, old_content, old_version = row

    # If the current live content is already the new prompt, no-op.
    if old_content == TAILORING_PROMPT_V2:
        return

    # Make sure the current live content exists as a version row (the 0018
    # migration backfilled this for pre-existing rows, but be defensive).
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
                "VALUES (gen_random_uuid(), :tid, 'tailoring', :v, :c)"
            ),
            {"tid": template_id, "v": old_version, "c": old_content},
        )

    new_version = old_version + 1
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions "
            "(id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, 'tailoring', :v, :c)"
        ),
        {"tid": template_id, "v": new_version, "c": TAILORING_PROMPT_V2},
    )
    bind.execute(
        sa.text(
            "UPDATE prompt_templates SET content = :c, version = :v "
            "WHERE id = :tid"
        ),
        {"c": TAILORING_PROMPT_V2, "v": new_version, "tid": template_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text(
            "SELECT id, version FROM prompt_templates WHERE kind = 'tailoring'"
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
