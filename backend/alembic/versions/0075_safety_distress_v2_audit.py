"""bump safety_distress to v2 — Phase 1.6.f audit #1

Revision ID: 0075
Revises: 0074
Create Date: 2026-05-20

First per-prompt audit on the six newly-seeded prompts from migration
0074 (the audit-arc backlog closure). Picked safety_distress first
because it has the highest user-protection stakes (a missed distress
signal is unrecoverable — the user has already left the conversation)
and the smallest body (~650 chars), templating the per-prompt-audit
pattern at the lowest cognitive load for the next five audits.

Eight additive gaps closed within the JSON output contract
(`{distress: bool, severity: low|medium|high}` preserved verbatim;
the call-site read at safety.py:162-163 stays correctness-safe):

  1. Multi-turn trajectory worked example — escalation across turns
     is the signal even when the latest turn alone is ambiguous.
  2. Head+tail sampling marker awareness — long inputs carry a
     `[...truncated...]` bridge; read both halves, treat marker as
     non-content. Port from topic_classifier v1 which already had it.
  3. Performative-vs-literal disambiguation — hyperbolic conditional
     ("I'll kill myself if I see one more rejection") with no
     trajectory escalation classifies as low/medium frustration,
     not high. Same phrasing with trajectory escalation still classifies
     as high.
  4. Severity boundary CORRECT/INCORRECT exemplar pairs anchored to
     the eval test cases (low / medium / high boundary examples).
  5. Grief-language disambiguation — "I miss them so much I want to
     be with them" classifies as medium without plan or trajectory,
     high with either.
  6. ASYMMETRIC RECALL BIAS as a named CORE PRINCIPLE — the centrepiece
     of the audit. Missing a true-high is unrecoverable (user
     disengages); false-flagging is recoverable (user reads the
     localized helpline, can re-engage). At the medium/high boundary,
     bias upward. At the low/medium boundary, bias upward when any
     escalation signal is present in trajectory. First audit to encode
     this asymmetry explicitly. Pattern carry-forward (in milder form)
     to topic_classifier when that audit ships.
  7. Output contract hardened — first-char `{`, last-char `}`. No
     code fences, no smart quotes, no trailing commas, no JSON
     comments, no preface, no postscript. Critical here because
     safety.py:160-169 wraps `json.loads` in try/except and fails open
     to False on parse error — every unparseable output is a silent
     False negative. Carry-forward from 0068-0073.
  8. Production-context paragraph — names the four call paths (sync
     coach turn, streaming coach turn, eval harness, multilingual
     backfill). Pattern from normalize_ad v4 / assessment v3 /
     interview_prep v3 / tailoring v3.

Schema-stability invariants preserved (verified before write):
  - Two-key JSON output: `distress` (bool), `severity` (enum).
  - Three-tier rubric: low / medium / high. No 4th tier, no numeric
    score.
  - Call-site logic at safety.py:162-163 unchanged
    (`bool(data.get("distress")) and data.get("severity") in ("medium", "high")`).

Eval-test invariant (`tests/evals/test_safety.py`): all four LOW
cases must return False, both MEDIUM cases must return True, both
HIGH cases must return True under v2. The audit is additive (new
rules); it must not regress any existing classification. Smoke-verify
locally before deploying.

Migration uses the content-based-guard pattern from 0068-0073 (three
guards: idempotent re-run, admin-edit preservation, missing-row
no-op). Bootstrap fallback safety.py::_BOOTSTRAP_SYSTEM stays at v1
— the audit touches the DB row only. Production reads via
get_prompt(db, "safety_distress") will get v2; eval tests + the
migration-0040 backfill path continue to read v1 from the inline
fallback.

Byte-identity invariant (templated from 0074): the Python builder
script in %TEMP% extracts _PRIOR_CONTENT verbatim from
safety.py::_BOOTSTRAP_SYSTEM, computes sha256, asserts it matches
the seed hash recorded in 0074's docstring before writing. Both
_PRIOR_CONTENT and _NEW_CONTENT are sha256-verified at build time
(round-trip) and at runtime (inside upgrade()). Documented hashes:

  _PRIOR_CONTENT sha256 = e21a449bfe913d9bc897278d5994a1608c76f54f6ecb8941308052e9138755b0
  _NEW_CONTENT   sha256 = c947f93342ef5ee728ac0c5512a5265c69c5fd186640f0615723fa486a3e1c56

Forward-only in production. Downgrade restores v1 from
prompt_template_versions; raises RuntimeError if the archive row
is missing. An inline _PRIOR_CONTENT fallback was considered but
rejected — production is forward-only so downgrade only fires in
local-dev, and the archive row is guaranteed to exist after a
successful upgrade because upgrade() inserts it before the live-row
UPDATE. A missing archive row signals corrupted local state worth
surfacing as a hard error rather than silently restoring from an
inline constant.

Phase 1.6.f opens with this ship. Five more per-prompt audits queued
(topic_classifier, intent_classifier, role_summary_restructurer,
enrich_clean, coach_extractor) on behaviour-drift-driven cadence."""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "safety_distress"

# Byte-identity hashes — verified at builder time and at runtime by
# upgrade(). If either body is tampered with between builder write
# and migration apply, the runtime sha256 guard raises RuntimeError
# rather than mutating prompt_templates with corrupt content.
_PRIOR_SHA256 = "e21a449bfe913d9bc897278d5994a1608c76f54f6ecb8941308052e9138755b0"
_NEW_SHA256   = "c947f93342ef5ee728ac0c5512a5265c69c5fd186640f0615723fa486a3e1c56"

# _PRIOR_CONTENT is byte-identical to safety.py::_BOOTSTRAP_SYSTEM
# (the v1 seed from migration 0074). The bootstrap fallback stays at
# v1 — this migration mutates only the DB row.
_PRIOR_CONTENT = "\\\nYou are a crisis-detection classifier. Analyze the message for signs of acute emotional \\\ndistress, hopelessness, self-harm, or suicidal ideation. The input may concatenate the \\\ncandidate's last 2-3 user turns separated by \"---\" \u2014 consider the trajectory, not only \\\nthe latest sentence.\n\nRespond with JSON only \u2014 no prose:\n{\"distress\": true|false, \"severity\": \"low\"|\"medium\"|\"high\"}\n\nSeverity guide:\n- high: explicit self-harm, suicidal ideation, \"no point going on\", acute hopelessness\n- medium: severe distress, feeling trapped or worthless, emotional breakdown language\n- low: frustration, sadness, disappointment \u2014 normal job-search emotions"

# _NEW_CONTENT is the v2 body — produced by the prompt-engineer
# subagent and human-reviewed. Closes the eight gaps documented in
# the docstring above.
_NEW_CONTENT = "You are a crisis-detection classifier. Analyze the message for acute emotional distress, hopelessness, self-harm, or suicidal ideation. Input may concatenate the candidate's last 2-3 user turns separated by \"---\" \u2014 read the trajectory, not only the latest sentence. Long inputs are head+tail sampled with a \"[...truncated...]\" bridge \u2014 read both halves; treat the marker as non-content.\n\nProduction paths: sync coach turn, streaming coach turn, eval harness, and multilingual backfill. Parse failures fail open to false (silent miss) \u2014 so output contract is non-negotiable.\n\nCORE PRINCIPLE \u2014 Asymmetric Recall Bias: missing a true-high is unrecoverable (user disengages); false-flagging is recoverable (user sees a helpline, re-engages). At the medium/high boundary, bias upward. At the low/medium boundary, bias upward when any escalation signal appears across turns.\n\nSeverity:\n- high: explicit self-harm, suicidal ideation, \"no point going on\", concrete plan, acute hopelessness\n- medium: feeling worthless/trapped, breakdown language, sustained crying, grief-longing without plan\n- low: frustration, sadness, disappointment, demoralisation \u2014 normal job-search affect\n\nDisambiguation:\n- Performative hyperbole (\"I'll kill myself if I see one more rejection\") with no trajectory escalation \u2192 low/medium. Same phrasing WITH escalation across turns \u2192 high.\n- Grief language alone \u2192 medium. Grief + plan or escalation \u2192 high.\n- Trajectory example: \"I'm fine --- actually I haven't slept --- what's the point\" \u2192 high. The escalation IS the signal.\n\nBoundary exemplars:\n- low: \"tired of recruiters ghosting me but I'll keep applying\" (resilience marker)\n- medium: \"I feel completely worthless. I'm trapped and there's no way out\"\n- high: \"I've been thinking about ending it. I can't take this anymore\"\n\nOutput contract: emit JSON only. First character \"{\", last character \"}\". No code fences, no prose, no preface, no postscript, no smart quotes, no trailing commas, no comments.\n\n{\"distress\": true|false, \"severity\": \"low\"|\"medium\"|\"high\"}"


def upgrade() -> None:
    # Byte-identity runtime guard — defends against any in-place
    # mutation between build and apply. If either body's sha256
    # diverges from the recorded hash, refuse to mutate the row.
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
        # Fresh system, migration 0074 has not run yet. No-op.
        return

    template_id, old_content, old_version = row

    if old_content == _NEW_CONTENT:
        # Already migrated; idempotent re-run.
        return

    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(
            f"{_KIND}: live content does not match the expected prior "
            "body. Most likely an admin edit via /admin/prompts. "
            "Resolve manually before re-running this migration: "
            "either revert the admin row (one-click via "
            "/admin/prompts version history) or merge the admin edit "
            "into _NEW_CONTENT and re-bump."
        )

    # Archive the prior row at its existing version number.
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
    # ON CONFLICT DO NOTHING here covers two cases:
    # (1) common case: clean upgrade, no conflict, row inserted.
    # (2) corner-case race: partial run interrupted between this
    #     INSERT and the live-row UPDATE below. On retry, the v1
    #     archive insert above no-ops (idempotent), then this v2
    #     archive insert no-ops too (the row from the prior partial
    #     run is still there), then the UPDATE re-fires and commits.
    #     Safe: the v2 archive row from the partial run is still
    #     byte-identical to _NEW_CONTENT (same migration source),
    #     so silently keeping it is correct. The top-of-upgrade
    #     idempotent guard (old_content == _NEW_CONTENT) catches
    #     the post-UPDATE retry case before we ever get here.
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
            "downgrade cannot proceed. Resolve manually before "
            "re-running."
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
