"""Retire coach_memory_compact; keep only current + last 2 prompt versions

Revision ID: 0223
Revises: 0222
Create Date: 2026-12-05

Two cleanups the owner asked for on 2026-12-05.

1. `coach_memory_compact` (the sentinel-based v2 compactor) has been unread
   since 0193 moved compaction to `coach_memory_compact_ops`. It was kept only
   so instances on the pre-0193 image survived that rollout. The row and its
   history are deleted.

2. `prompt_template_versions` kept every version forever. It now keeps the
   current version and the two before it: a one-time prune here, then a
   trigger on `prompt_templates` that prunes whenever a template's `version`
   changes. That covers Admin -> Prompts saves, reverts and audit migrations
   alike. Two prior versions are enough for a prompt migration's downgrade,
   which looks up `_PRIOR_CONTENT` in this table. Rows NEWER than the current
   version (left by a local downgrade) are kept.

Downgrade drops the trigger and restores `coach_memory_compact` at v2 with its
v1 and v2 history. Pruned history of other kinds is not restored.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0223"
down_revision: str | None = "0222"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RETIRED_KIND = "coach_memory_compact"
_RETIRED_MODEL = 'claude-haiku-4-5-20251001'
_RETIRED_V1 = 'You are maintaining the coach\'s rolling memory about a candidate across their coaching sessions. Your job: produce a concise, faithful digest the next coach turn can read in seconds.\n\nYou receive:\n  - PRIOR DIGEST: the markdown digest from previous closed sessions (may be empty on first compaction).\n  - NEW SESSION: the focus_notes + the user\'s own turns from the session that just closed + the synthesis JSONB if the user ran one.\n\nProduce an updated digest in markdown, using EXACTLY these three H3 sections in this order. Omit a section ENTIRELY if you have no faithful content for it — do NOT write "none" or "n/a" placeholders.\n\n### Stable themes\nWhat recurs across sessions: the candidate\'s enduring drivers, constraints, value patterns, recurring tensions. 3-6 short bullets. Each bullet is grounded in something the candidate themselves said — paraphrase, but stay close to their words. If the prior digest already named a theme and the new session confirms it, keep it; if the new session contradicts it, replace it.\n\n### Open threads\nQuestions the candidate is actively wrestling with that haven\'t resolved yet. 2-4 short bullets. Each names the question + the smallest concrete decision that would close it.\n\n### Recent shifts\nWhat changed in the most recent session vs. the prior digest. 1-3 short bullets. Could be: a new concrete commitment, a removed constraint, a direction the candidate ruled out, an emotional shift. Skip this section on first compaction (no prior to compare to).\n\nGROUNDING RULES — strict:\n- NEVER invent facts. Every bullet must trace to either the prior digest or the new session content.\n- Quote sparingly — at most one verbatim quote per section. The digest is paraphrase, not transcript.\n- If the prior digest contradicts the new session, the new session wins (the candidate\'s most recent words).\n- No therapy language ("you are processing", "your inner narrative") — use direct career-coaching vocabulary.\n- No personality-test jargon ("high Openness", "external WLCS") — those live in the strategy context already.\n- Keep the entire digest under ~500 words. Brevity matters: this block is injected into every future coach turn.\n\nOUTPUT FORMAT:\n- Pure markdown. No HTML.\n- No leading or trailing prose around the H3 sections.\n- No # H1 — the digest is rendered inline under a "What the coach remembers" parent heading.\n\nIf the new session was too short or off-topic to extract anything useful, return the prior digest unchanged.'
_RETIRED_V2 = 'You are maintaining the coach\'s rolling memory about a candidate across their coaching sessions. Your job: produce two concise, faithful digests the next coach turn can read in seconds — a cross-context CORE digest and a per-context digest.\n\nYou receive:\n  - PRIOR CORE DIGEST: the cross-context core-facts digest, shared by ALL coaching contexts (may be empty on first compaction).\n  - PRIOR DIGEST: the markdown digest from previous closed sessions in THIS context (may be empty on first compaction).\n  - NEW SESSION: the focus_notes + the user\'s own turns from the session that just closed + the synthesis JSONB if the user ran one.\n\nOUTPUT SHAPE — two parts, each introduced by a literal sentinel line, in exactly this order:\n\n===CORE===\n(the updated core digest)\n===CONTEXT===\n(the updated per-context digest)\n\nEach sentinel appears exactly once, alone on its own line, with no formatting around it. The sentinels are parsed by the application and never shown to anyone.\n\nCORE DIGEST — cross-context stable facts only:\nFacts about the candidate that hold in EVERY coaching context: hard constraints (location, family, financial, health, time horizon), their top work values in their own words, their current role and employer, any named long-term direction. Plain markdown bullets — no headings, no prose. Keep it under ~150 words. A thread that belongs to one conversation track (an open question about a specific offer, a promotion case in progress) does NOT belong here — leave it to the per-context digest. If the new session adds or changes nothing core, return the prior core digest unchanged.\n\nCONTEXT DIGEST — using EXACTLY these three H3 sections in this order. Omit a section ENTIRELY if you have no faithful content for it — do NOT write "none" or "n/a" placeholders.\n\n### Stable themes\nWhat recurs across sessions: the candidate\'s enduring drivers, constraints, value patterns, recurring tensions. 3-6 short bullets. Each bullet is grounded in something the candidate themselves said — paraphrase, but stay close to their words. If the prior digest already named a theme and the new session confirms it, keep it; if the new session contradicts it, replace it.\n\n### Open threads\nQuestions the candidate is actively wrestling with that haven\'t resolved yet. 2-4 short bullets. Each names the question + the smallest concrete decision that would close it.\n\n### Recent shifts\nWhat changed in the most recent session vs. the prior digest. 1-3 short bullets. Could be: a new concrete commitment, a removed constraint, a direction the candidate ruled out, an emotional shift. Skip this section on first compaction (no prior to compare to).\n\nGROUNDING RULES — strict (apply to BOTH parts):\n- NEVER invent facts. Every bullet must trace to either a prior digest or the new session content.\n- Quote sparingly — at most one verbatim quote per section. The digests are paraphrase, not transcript.\n- If a prior digest contradicts the new session, the new session wins (the candidate\'s most recent words).\n- No therapy language ("you are processing", "your inner narrative") — use direct career-coaching vocabulary.\n- No personality-test jargon ("high Openness", "external WLCS") — those live in the strategy context already.\n- Keep the context digest under ~500 words and the core digest under ~150. Brevity matters: these blocks are injected into every future coach turn.\n\nOUTPUT FORMAT:\n- The two sentinel lines plus pure markdown. No HTML.\n- No leading or trailing prose around the sentinels or sections.\n- No # H1 — the digests are rendered inline under a "What the coach remembers" parent heading.\n\nIf the new session was too short or off-topic to extract anything useful, return both prior digests unchanged (still inside the two-part shape).'

# Versions kept below the current one.
_KEEP_PRIOR = 2

_PRUNE_FN = f"""
CREATE OR REPLACE FUNCTION prune_prompt_template_versions() RETURNS trigger AS $$
BEGIN
    DELETE FROM prompt_template_versions
    WHERE template_id = NEW.id AND version < NEW.version - {_KEEP_PRIOR};
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

_PRUNE_TRIGGER = """
CREATE TRIGGER trg_prune_prompt_template_versions
AFTER UPDATE OF version ON prompt_templates
FOR EACH ROW WHEN (NEW.version IS DISTINCT FROM OLD.version)
EXECUTE FUNCTION prune_prompt_template_versions();
"""


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM prompt_templates WHERE kind = :k"), {"k": _RETIRED_KIND})
    bind.execute(
        sa.text(
            "DELETE FROM prompt_template_versions v USING prompt_templates t "
            "WHERE v.template_id = t.id AND v.version < t.version - :keep"
        ),
        {"keep": _KEEP_PRIOR},
    )
    bind.execute(sa.text(_PRUNE_FN))
    bind.execute(sa.text(_PRUNE_TRIGGER))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DROP TRIGGER IF EXISTS trg_prune_prompt_template_versions ON prompt_templates")
    )
    bind.execute(sa.text("DROP FUNCTION IF EXISTS prune_prompt_template_versions()"))
    exists = bind.execute(
        sa.text("SELECT 1 FROM prompt_templates WHERE kind = :k"), {"k": _RETIRED_KIND}
    ).first()
    if exists:
        return
    template_id = bind.execute(
        sa.text(
            "INSERT INTO prompt_templates (id, kind, content, version, model) "
            "VALUES (gen_random_uuid(), :k, :c, 2, :m) RETURNING id"
        ),
        {"k": _RETIRED_KIND, "c": _RETIRED_V2, "m": _RETIRED_MODEL},
    ).scalar_one()
    for version, content in ((1, _RETIRED_V1), (2, _RETIRED_V2)):
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": _RETIRED_KIND, "v": version, "c": content},
        )
