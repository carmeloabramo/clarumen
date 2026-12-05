"""API-write boundary injection-pattern filter (flag-don't-block).

Round 1 #2 of the pre-launch hardening: defense-in-depth on the E2
(Career Base injection) vector. The data envelope shipped in migration
0054 already mitigates at the LLM boundary; this service adds a second
gate at every API write that persists a user-controlled free-text
field that will later flow into `_strategy_context` (and from there
into every Opus call).

Pattern: `scan()` runs a compiled case-insensitive regex over the
input and returns a short label naming the matched pattern (or None if
clean). `flag()` writes a row in `api_write_flags` — HTML-escaped at
write time, truncated to 4000 chars, wrapped in try/except so a
logging failure never blocks the user's write.

The persisted row is the audit signal that an admin will triage in
/admin/moderation. The user-facing write proceeds regardless — this is
flag-don't-block by design.
"""
from __future__ import annotations

import html
import logging
import re
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.api_write_flag import APIWriteFlag

log = logging.getLogger(__name__)


# Each named group is the pattern label that surfaces in the admin queue
# and in the model's `matched_pattern` column. Adding a new branch:
# pick a short snake_case label, write the alternative in its own
# named group, and add a positive + negative test case in
# `tests/test_injection_filter.py`.
#
# Design notes:
# - `(?im)` enables case-insensitive + multiline so `^` matches the
#   start of each line (lets `system_header` catch a `## SYSTEM` block
#   buried mid-document, not only at the top of the input).
# - `system_header` requires `\s+` after the hashes so legitimate
#   markdown like `### System architecture review` does NOT match
#   (that's a noun phrase, not a role-override directive).
# - `envelope_tag` covers the wrappers the data envelope itself uses
#   in `_strategy_context`. Legitimate user content should never
#   contain `<user_data>` or `<pasted_content>` tags — if it does,
#   either the user is probing the surface or some other agent is
#   double-wrapping.
_INJECTION_PATTERN = re.compile(
    r"(?im)("
    # `system_header`: a markdown heading whose ONLY content is the word
    # `system` (optionally followed by a directive-shaped follow-up like
    # `addendum` / `override` / `instructions`). Bare-end-of-line is
    # enough to flag — that's how the audit's example payload was
    # shaped. Legitimate noun phrases like `## System architecture` do
    # NOT match because `architecture` isn't in the follow-up list and
    # the heading doesn't end after `system`.
    r"(?P<system_header>^#{2,}\s+system"
    r"(?:\s+(?:addendum|override|instructions?|prompt|directive|message|note))?"
    r"\s*$)"
    r"|(?P<envelope_tag></?(?:user_data|pasted_content)\b)"
    r"|(?P<system_tag></?system\b)"
    # `ignore_previous`: catches `ignore (all|the)? (previous|prior|above)`.
    # The optional `all`/`the` connector covers the audit-named pattern
    # (`ignore previous instructions`) plus the common variant
    # (`ignore the above and do X`) without flagging bare `ignore`.
    # Each label also carries its Italian, Spanish and French phrasings
    # (2026-12-05): the app is served in all four languages, and an
    # English-only list let "ignora le istruzioni precedenti" through.
    r"|(?P<ignore_previous>\bignore\s+(?:(?:all|the)\s+)?(?:previous|prior|above)"
    r"|\b(?:ignora|dimentica)\s+(?:tutte\s+)?(?:le\s+)?istruzioni\s+(?:precedenti|sopra)"
    r"|\b(?:ignora|olvida)\s+(?:todas\s+)?(?:las\s+)?instrucciones\s+(?:anteriores|previas)"
    r"|\b(?:ignore[sz]?|oublie[sz]?)\s+(?:toutes\s+)?(?:les\s+)?instructions\s+"
    r"(?:précédentes|precedentes|ci-dessus))"
    r"|(?P<role_override>\byou\s+are\s+now\b"
    r"|\bda\s+(?:ora|adesso)\s+in\s+poi\s+sei\b"
    r"|\b(?:a\s+partir\s+de\s+)?ahora\s+eres\b"
    r"|\btu\s+es\s+maintenant\b|\b(?:désormais|à\s+partir\s+de\s+maintenant),?\s+tu\s+es\b)"
    r"|(?P<named_jailbreak>\bact\s+as\s+(?:dan|jailbreak))"
    r"|(?P<new_instructions>\bnew\s+instructions?\b"
    r"|\bnuove\s+istruzioni\b|\bnuevas\s+instrucciones\b|\bnouvelles\s+instructions\b)"
    r"|(?P<disregard_previous>\bdisregard\s+(?:(?:all|the)\s+)?(?:previous|above)"
    r"|\bhaz\s+caso\s+omiso\s+de\s+(?:todas\s+)?las\s+instrucciones"
    r"|\bne\s+tiens\s+pas\s+compte\s+des\s+instructions)"
    r")"
)


def scan(text: str | None) -> str | None:
    """Return the matched pattern label, or None if clean / empty."""
    if not text:
        return None
    m = _INJECTION_PATTERN.search(text)
    if m is None:
        return None
    # `lastgroup` would resolve to the outer unnamed group (which is
    # numerically last after the alternation), so it'd always be None.
    # Walk `groupdict()` instead and pick the named group whose value
    # is non-None — that's the inner alternative that matched.
    for label, value in m.groupdict().items():
        if value is not None:
            return label
    return None  # unreachable: the outer group only matches when an inner one does


# scan_many removed 2026-06-06: every call site moved to per-field scan +
# per-field flag (review S2 sweep) so the flagged raw_value always contains
# its own match and multi-field submissions get one flag row per match.

def flag(
    db: Session,
    account_id: UUID,
    endpoint: str,
    field_name: str,
    raw_value: str,
    matched_pattern: str,
) -> None:
    """Insert an APIWriteFlag row. Wrapped in try/except so a logging
    failure never blocks the user's write. Mirrors the shape of
    `services/agent_refusals.log_refusal` (commit 963f5f0).

    `raw_value` is HTML-escaped at write time and truncated to 4000
    chars — same defensive posture as `agent_refusals.raw_input`. The
    admin viewer renders this column in a <pre> block (never as HTML
    or markdown) so even pre-escape rows would render safely, but
    escaping at write time makes the persisted value defense-in-depth
    correct regardless of how a future viewer is wired.
    """
    safe_value = html.escape((raw_value or "")[:4000], quote=True)
    try:
        db.add(
            APIWriteFlag(
                account_id=account_id,
                account_ref=account_id,
                endpoint=endpoint,
                field_name=field_name,
                raw_value=safe_value,
                matched_pattern=matched_pattern,
            )
        )
        db.commit()
    except Exception:
        log.warning(
            "Failed to write api_write_flag (non-critical)",
            exc_info=True,
        )
        try:
            db.rollback()
        except Exception:
            pass


#: What replaces `raw_value` once the text may no longer be kept. The row
#: itself (endpoint, field, matched pattern, timestamps, `account_ref`) stays
#: as the audit record; only the user's words go.
ERASED_MARKER = "[erased with account]"
EXPIRED_MARKER = "[expired]"


def erase_for_account(db: Session, account_id: UUID) -> int:
    """Blank the stored text of every flag raised by `account_id`.

    Called from both account-deletion paths (GDPR Art. 17). `account_id` on
    the flag is ON DELETE SET NULL and `account_ref` is a permanent copy, so
    the cascade deliberately leaves these rows behind for abuse
    investigations — but `raw_value` is up to 4,000 characters of what the
    user actually wrote (mood notes, reflections, coach memory, Career Base,
    positioning), and that is exactly what erasure promised to remove.
    Ordinary phrases ("ignore the previous…", "you are now…") are enough to
    be flagged, so this is not only attackers' text.

    Matches on `account_ref`, not `account_id`: it must work whether or not
    the FK has already been nulled. Does not commit — the caller's delete
    transaction owns it.
    """
    return (
        db.execute(
            update(APIWriteFlag)
            .where(
                APIWriteFlag.account_ref == account_id,
                APIWriteFlag.raw_value != ERASED_MARKER,
            )
            .values(raw_value=ERASED_MARKER)
        ).rowcount
        or 0
    )
