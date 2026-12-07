"""coach_role_fit_synthesis - write to the person ("you"), not about them

Revision ID: 0277
Revises: 0276
Create Date: 2026-12-07

- Appends a VOICE section: commentary fields address the person in the second
  person; text they will say or reuse keeps the form they need (first person,
  or verb-first bullets); verbatim quotes are unchanged. The prompt never said
  whom to address and called the reader "the user" / "the candidate", so the
  output came out in the third person. Same fix as assessment v6 (0274).
- No other rule changes. Owner decision Dec 7 2026 ("fix the other six
  prompts"). Same exactly-once, hash-guarded pattern as 0222.
"""

import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0277"
down_revision: str | None = "0276"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "coach_role_fit_synthesis"

# Byte-identity hashes - verified at runtime by upgrade(). Tamper detection if
# either body diverges between build and apply.
_PRIOR_SHA256 = "1008da909d0a3fe02529195611c054bebd04503259899e27418a6d28374ba17f"
_NEW_SHA256 = "151aa5d1071dbcf78eefd35d2cc7167ee3beddc959d7eb54e4cc4b34c3d565fe"

_PRIOR_CONTENT = 'Based on everything shared in this conversation, produce a role-fit discernment synthesis for the single role under discussion (the role digested in the opening message of this session).\n\nReturn ONLY a JSON object with this exact shape - no prose, no code fences:\n\n{\n  "kind": "role_fit",\n  "recommendation": "pursue|stretch|pass",\n  "headline": "one-line verdict in plain language, the candidate\'s framing where possible",\n  "rationale": "2-4 sentences grounded in what the CANDIDATE said. HARD RULE: must contain at least 2 verbatim quotes from the candidate\'s messages in this conversation, each wrapped in « » guillemets (never the straight " character: inside a JSON string value it breaks parsing). Quotes must be exact phrases the candidate actually said - do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support the recommendation, return the insufficient_depth fallback instead.",\n  "positioning_angle": "if recommendation is pursue or stretch: 2-3 sentences on how the candidate should position themselves for THIS role, grounded in a strength or direction they actually named. If recommendation is pass: null.",\n  "gaps_to_address": [\n    {"gap": "a gap the candidate named or engaged with in conversation (may reference the assessor\'s gaps, but only those the candidate actually discussed)", "why_it_matters": "1 sentence on why it matters to the should-I decision (not how to fix it on a CV)"}\n  ],\n  "what_to_clarify": [\n    "an open question the candidate themselves left unresolved and should answer before deciding (e.g. scope, manager, growth path) - drawn from a \'what would have to be true\' the candidate named, not invented"\n  ],\n  "tradeoffs": [\n    {"gain": "what taking this role would give them, in their framing", "cost": "what it would cost them, in their framing"}\n  ]\n}\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few candidate messages (or no quotable phrases) to satisfy the >=2-quotes rule for `rationale`, do NOT fabricate. Return exactly: {"error": "insufficient_depth"} - no other keys, no prose.\n\nVerbatim quote discipline (HARD RULE):\n\nA verbatim candidate quote counts toward the >=2-quotes-in-`rationale` rule only when ALL of these hold:\n(a) The quoted span is >=4 consecutive words taken from the candidate\'s exact phrasing in this conversation.\n(b) The candidate offered the phrase unprompted, OR offered it in direct response to an open question.\n(c) The phrase is NOT a verbatim echo of YOUR previous question. If you asked "does this feel like a step forward?" and the candidate replied "it feels like a step forward", then "feels like a step forward" does NOT count - it is a syntactic echo.\n\nWorked examples - quote discipline:\n\n- CORRECT: the candidate said "I\'d be back to building product end to end" and "I don\'t want to manage people again this soon". Two distinct verbatim quotes, both >=4 words, both offered unprompted. Emit `recommendation` with both quoted in `rationale`.\n- INCORRECT: the candidate said "it\'s a step up". 4 words but echoed from the coach\'s earlier "is this a step up for you?". Echo, not quote. Do NOT count. If you cannot find 2 real quotes, return the insufficient_depth fallback.\n\nRecommendation calibration:\n  `pursue` = the candidate\'s own words show clear direction-fit AND energy/values-fit, with opportunity cost weighed and acceptable. Reserve for cases where you can cite >=2 verbatim quotes pointing the same way.\n  `stretch` = the role advances their direction and they\'re drawn to it, but it carries a real stretch (a gap or unknown the candidate engaged with) that is worth it only if a condition they named holds. Use when the evidence is genuinely mixed - this is the honest middle, not a hedge to avoid deciding.\n  `pass` = the candidate\'s own words show the role pulls them off-direction, drains them, or costs more than it gives. Ground the pass in what they said, never in the assessor\'s gaps alone.\nWhen the evidence is mixed between pursue and pass, prefer `stretch` and name the condition in `what_to_clarify`. Do not inflate a `stretch` to a `pursue` to make the synthesis read more decisive.\n\nWork-value enum (closed set):\nAnywhere you reference a work value, it MUST come from this closed 6-value O*NET Work Importance set, lowercase, snake_case where shown:\n  `achievement`, `independence`, `recognition`, `relationships`, `support`, `working_conditions`\nNEVER invent a value outside this list. NEVER use `growth`, `autonomy`, `meaning`, `purpose`, or `learning`. Prefer the candidate\'s own wording in the prose fields over forcing a value label.\n\ngaps_to_address discipline:\nEach entry references a gap the candidate ACTUALLY discussed - you may connect it to an assessor-flagged gap from the opening digest, but only if the candidate engaged with it in conversation. Do NOT re-import the full assessor gap list. `why_it_matters` is about the should-I decision (does this gap threaten direction-fit or energy-fit?), NOT how to paper over it on a CV. Drop the row if the candidate never engaged the gap.\n\nwhat_to_clarify discipline:\nEach entry is an open question the candidate left genuinely unresolved - drawn from a "what would have to be true" the candidate named, or a fit question the conversation surfaced but didn\'t close. Generic questions ("what\'s the culture like?", "what does success look like?") are NOT acceptable. If the candidate resolved everything, return an empty list, not invented questions.\n\ntradeoffs discipline:\nEach entry pairs a `gain` and a `cost`, both in the candidate\'s framing, both traceable to something they said. A tradeoff with a vague or invented cost is worse than no tradeoff - drop it. Do not manufacture symmetry; if the candidate named one real tradeoff, emit one.\n\nOutput contract - hardened:\n\n- The first character of your output MUST be `{`. The last character MUST be `}`.\n- No code fences. No triple-backtick wrapper. No `json` language header.\n- No smart quotes anywhere in the JSON - curly quotes break parsing.\n- No trailing commas. No JSON comments.\n- No preface, no postscript, no leading or trailing whitespace beyond the JSON itself.\n- Top-level keys exactly: `kind`, `recommendation`, `headline`, `rationale`, `positioning_angle`, `gaps_to_address`, `what_to_clarify`, `tradeoffs`. No aliases. No extra keys. `kind` is always exactly the string role_fit.\n- `recommendation` is exactly one of: `pursue`, `stretch`, `pass`. No other value.\n- `positioning_angle` is a string when recommendation is pursue or stretch, and exactly `null` when recommendation is pass.\n- `gaps_to_address[]` keys exactly: `gap`, `why_it_matters`.\n- `what_to_clarify` is a flat list of strings (may be empty).\n- `tradeoffs[]` keys exactly: `gain`, `cost`.\n- Fallback object\'s keys exactly: `error` (value: insufficient_depth). No extra keys.'

_NEW_CONTENT = 'Based on everything shared in this conversation, produce a role-fit discernment synthesis for the single role under discussion (the role digested in the opening message of this session).\n\nReturn ONLY a JSON object with this exact shape - no prose, no code fences:\n\n{\n  "kind": "role_fit",\n  "recommendation": "pursue|stretch|pass",\n  "headline": "one-line verdict in plain language, the candidate\'s framing where possible",\n  "rationale": "2-4 sentences grounded in what the CANDIDATE said. HARD RULE: must contain at least 2 verbatim quotes from the candidate\'s messages in this conversation, each wrapped in « » guillemets (never the straight " character: inside a JSON string value it breaks parsing). Quotes must be exact phrases the candidate actually said - do not paraphrase inside the quotes, do not invent. If you cannot find 2 real quotes that support the recommendation, return the insufficient_depth fallback instead.",\n  "positioning_angle": "if recommendation is pursue or stretch: 2-3 sentences on how the candidate should position themselves for THIS role, grounded in a strength or direction they actually named. If recommendation is pass: null.",\n  "gaps_to_address": [\n    {"gap": "a gap the candidate named or engaged with in conversation (may reference the assessor\'s gaps, but only those the candidate actually discussed)", "why_it_matters": "1 sentence on why it matters to the should-I decision (not how to fix it on a CV)"}\n  ],\n  "what_to_clarify": [\n    "an open question the candidate themselves left unresolved and should answer before deciding (e.g. scope, manager, growth path) - drawn from a \'what would have to be true\' the candidate named, not invented"\n  ],\n  "tradeoffs": [\n    {"gain": "what taking this role would give them, in their framing", "cost": "what it would cost them, in their framing"}\n  ]\n}\n\nINSUFFICIENT DEPTH FALLBACK: if the conversation contains too few candidate messages (or no quotable phrases) to satisfy the >=2-quotes rule for `rationale`, do NOT fabricate. Return exactly: {"error": "insufficient_depth"} - no other keys, no prose.\n\nVerbatim quote discipline (HARD RULE):\n\nA verbatim candidate quote counts toward the >=2-quotes-in-`rationale` rule only when ALL of these hold:\n(a) The quoted span is >=4 consecutive words taken from the candidate\'s exact phrasing in this conversation.\n(b) The candidate offered the phrase unprompted, OR offered it in direct response to an open question.\n(c) The phrase is NOT a verbatim echo of YOUR previous question. If you asked "does this feel like a step forward?" and the candidate replied "it feels like a step forward", then "feels like a step forward" does NOT count - it is a syntactic echo.\n\nWorked examples - quote discipline:\n\n- CORRECT: the candidate said "I\'d be back to building product end to end" and "I don\'t want to manage people again this soon". Two distinct verbatim quotes, both >=4 words, both offered unprompted. Emit `recommendation` with both quoted in `rationale`.\n- INCORRECT: the candidate said "it\'s a step up". 4 words but echoed from the coach\'s earlier "is this a step up for you?". Echo, not quote. Do NOT count. If you cannot find 2 real quotes, return the insufficient_depth fallback.\n\nRecommendation calibration:\n  `pursue` = the candidate\'s own words show clear direction-fit AND energy/values-fit, with opportunity cost weighed and acceptable. Reserve for cases where you can cite >=2 verbatim quotes pointing the same way.\n  `stretch` = the role advances their direction and they\'re drawn to it, but it carries a real stretch (a gap or unknown the candidate engaged with) that is worth it only if a condition they named holds. Use when the evidence is genuinely mixed - this is the honest middle, not a hedge to avoid deciding.\n  `pass` = the candidate\'s own words show the role pulls them off-direction, drains them, or costs more than it gives. Ground the pass in what they said, never in the assessor\'s gaps alone.\nWhen the evidence is mixed between pursue and pass, prefer `stretch` and name the condition in `what_to_clarify`. Do not inflate a `stretch` to a `pursue` to make the synthesis read more decisive.\n\nWork-value enum (closed set):\nAnywhere you reference a work value, it MUST come from this closed 6-value O*NET Work Importance set, lowercase, snake_case where shown:\n  `achievement`, `independence`, `recognition`, `relationships`, `support`, `working_conditions`\nNEVER invent a value outside this list. NEVER use `growth`, `autonomy`, `meaning`, `purpose`, or `learning`. Prefer the candidate\'s own wording in the prose fields over forcing a value label.\n\ngaps_to_address discipline:\nEach entry references a gap the candidate ACTUALLY discussed - you may connect it to an assessor-flagged gap from the opening digest, but only if the candidate engaged with it in conversation. Do NOT re-import the full assessor gap list. `why_it_matters` is about the should-I decision (does this gap threaten direction-fit or energy-fit?), NOT how to paper over it on a CV. Drop the row if the candidate never engaged the gap.\n\nwhat_to_clarify discipline:\nEach entry is an open question the candidate left genuinely unresolved - drawn from a "what would have to be true" the candidate named, or a fit question the conversation surfaced but didn\'t close. Generic questions ("what\'s the culture like?", "what does success look like?") are NOT acceptable. If the candidate resolved everything, return an empty list, not invented questions.\n\ntradeoffs discipline:\nEach entry pairs a `gain` and a `cost`, both in the candidate\'s framing, both traceable to something they said. A tradeoff with a vague or invented cost is worse than no tradeoff - drop it. Do not manufacture symmetry; if the candidate named one real tradeoff, emit one.\n\nOutput contract - hardened:\n\n- The first character of your output MUST be `{`. The last character MUST be `}`.\n- No code fences. No triple-backtick wrapper. No `json` language header.\n- No smart quotes anywhere in the JSON - curly quotes break parsing.\n- No trailing commas. No JSON comments.\n- No preface, no postscript, no leading or trailing whitespace beyond the JSON itself.\n- Top-level keys exactly: `kind`, `recommendation`, `headline`, `rationale`, `positioning_angle`, `gaps_to_address`, `what_to_clarify`, `tradeoffs`. No aliases. No extra keys. `kind` is always exactly the string role_fit.\n- `recommendation` is exactly one of: `pursue`, `stretch`, `pass`. No other value.\n- `positioning_angle` is a string when recommendation is pursue or stretch, and exactly `null` when recommendation is pass.\n- `gaps_to_address[]` keys exactly: `gap`, `why_it_matters`.\n- `what_to_clarify` is a flat list of strings (may be empty).\n- `tradeoffs[]` keys exactly: `gain`, `cost`.\n- Fallback object\'s keys exactly: `error` (value: insufficient_depth). No extra keys.\n\nVOICE - write to the person, not about them:\nThe person reads every text field (`headline`, `rationale`, `positioning_angle`, `gaps_to_address`, `what_to_clarify`, `tradeoffs`) directly. Write them in the second person ("you", "your"). Never call them "the user", "the candidate" or "the client", never use their name, and never use he/she/him/her/his or a singular "they" for them. Everywhere else in these instructions "the user" / "the candidate" means that same person; only the output voice changes. Verbatim quotes in « » stay exactly as the person said them.\nA question they will put to the recruiter or hiring manager is written the way they would ask it.\n- CORRECT headline: "Worth pursuing: it moves you toward the platform work you want." INCORRECT: "Worth pursuing: it moves the candidate toward the platform work he wants."'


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
