"""Restructure a free-flow role summary into 3-6 short bullet points.

Used by Career Base on save (and by migration 0040 for backfill). The user
writes prose into the summary textarea; we keep the prose as canonical and
derive a bullet projection for display on the timeline card.

Bypasses ``agents.__init__.call()`` for the same reasons safety.py and
topic_classifier.py do: this is a small, synchronous, Haiku-only text
reshape that does not need budget gating or per-account usage charging
(it runs even for migration backfill, where there's no logged-in user
context). Failure must never block a save — returns ``[]`` on any error.
"""
from __future__ import annotations

import logging
import time
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    HAIKU_MODEL,
    _extract_json,
    _wrap_pasted,
    bypass_model,
    get_prompt,
    llm_configured,
    make_sync_client,
    record_bypass_usage,
    request_options,
    resolve_model,
    response_text,
    sdk_timeout,
)

log = logging.getLogger(__name__)

# Kept as a module-level alias for callers that already import the symbol;
# new code should reference `HAIKU_MODEL` directly from `app.agents`.
RESTRUCTURER_MODEL = HAIKU_MODEL

# Bootstrap-frozen fallback. Production reads via
# ``get_prompt(db, "role_summary_restructurer")``. This constant is
# the fallback for paths without a ``db``: the backfill in migration
# ``0040_role_summary_bullets`` (which calls this function before
# migration 0074 has applied — even on fresh installs, 0040 runs
# before 0074) and the fail-open branch when ``get_prompt`` raises.
# Do not edit this constant; edit the DB row via /admin/prompts
# (with a content-based-guard migration) instead.
#
# SEEDED: migration 0074 (Phase 1.6.e #3 bootstrap, 2026-05-20). Byte
#         content matches what 0074 seeded at version=1 — sha256 prefix
#         d7c1fad92382faed... (full hash in 0074's docstring).
# DIVERGENCE: migration 0079 (Phase 1.6.f audit #5, 2026-05-20) bumped
#         the DB row to v2 with seven additive gap closures (PRODUCTION
#         CONTEXT block, 4-source authority cascade + asymmetric-floor
#         caveat, thin-prose/rich-prose CORRECT/INCORRECT exemplars,
#         anti-fabrication exemplar, language-preserve exemplar,
#         hardened output contract, verb-first discipline). This
#         fallback stays at v1 by design — eval tests + migration
#         0040 backfill keep a stable reference; see the 2026-05-20
#         audit ADR in docs/13-decisions.md. When the next audit
#         migration on this kind ships (0NNN), bump the DIVERGENCE
#         line above with the new migration number rather than
#         mutating this constant.
_BOOTSTRAP_SYSTEM = """You restructure a free-flow role description into a short bullet list.

Rules:
- Output 3 to 6 bullets. Never more, never fewer (if the prose is too thin for 3, repeat the strongest signal as a single bullet rather than padding).
- Each bullet is at most 120 characters, action-oriented, and starts with a verb when possible.
- Preserve the user's voice, facts, numbers, technologies, and proper nouns exactly.
- Never invent responsibilities, metrics, dates, employers, or technologies the prose does not mention.
- Drop filler ("I was responsible for", "My role involved") — keep the substance.
- Keep the original language of the prose. If the prose is in Italian, write Italian bullets.

Respond ONLY with JSON in this exact shape:
{"bullets": ["...", "...", "..."]}
"""


# Runaway guard for a single timeline bullet. The Career Base is the canonical
# master record, not CV output — the timeline renders bullets as free-wrapping
# list items (CareerBase.tsx), so a one-to-two-line bullet displays in full.
# CV-grade length discipline is enforced downstream in tailoring, not here. The
# prompt aims for "one or two lines (~200 chars)"; this ceiling sits well above
# that so normal bullets are never trimmed and only a genuinely runaway bullet
# gets cut — always on a word boundary, never mid-word.
_MAX_BULLET_CHARS = 280

# Connector tokens a trimmed bullet must never end on: a word-boundary cut can
# still leave a dangling "… and" / "… with" / "… Finance, and", which reads like
# a bug. Dropped (with any trailing comma) before the ellipsis.
_TRAILING_CONNECTORS = frozenset(
    {"and", "or", "with", "for", "to", "of", "the", "a", "an", "&"}
)


def _truncate_bullet(s: str) -> str:
    """Cap a bullet at _MAX_BULLET_CHARS without ever cutting mid-word.

    Runaway guard only — normal one-to-two-line bullets are well under the
    ceiling and pass through untouched. When a genuinely overlong bullet is
    trimmed, back up to the last word boundary and drop a trailing connector
    so the cut never reads like an error.
    """
    if len(s) <= _MAX_BULLET_CHARS:
        return s
    cut = s[: _MAX_BULLET_CHARS - 1]
    sp = cut.rfind(" ")
    if sp != -1:  # a space was found — back up to the word boundary
        cut = cut[:sp]
    words = cut.rstrip().split(" ")
    while words and words[-1].rstrip(",").lower() in _TRAILING_CONNECTORS:
        words.pop()
    return " ".join(words).rstrip().rstrip(",") + "…"


def _resolve_system(db: Session | None) -> str:
    if db is None:
        return _BOOTSTRAP_SYSTEM
    try:
        return get_prompt(db, "role_summary_restructurer")
    except Exception:
        log.warning(
            "role_summary_restructurer get_prompt failed (falling back to bootstrap)",
            exc_info=True,
        )
        return _BOOTSTRAP_SYSTEM


def restructure_role_summary(
    prose: str, db: Session | None = None, *, account_id: UUID | None = None
) -> list[str]:
    """Return a list of 1-6 short bullets derived from ``prose`` (no floor
    since v3: thin prose gives fewer bullets rather than invented ones).

    Returns an empty list on any failure (missing API key, network error,
    parse failure, empty input). Callers should persist the empty list and
    the raw prose so the UI can fall back to the line-clamped display.

    ``db`` is optional. Production (``api/career_base.py``) passes a Session
    so the prompt body comes from ``prompt_templates``. Migration 0040's
    backfill calls without a ``db`` and falls back to ``_BOOTSTRAP_SYSTEM``.

    The DB row diverged from the fallback at migration 0079 (Phase 1.6.f
    audit #5) — the row is now v2; the fallback stays at v1. Production
    paths read v2 from the DB; the migration-0040 backfill (and any
    future eval suite) reads v1 from the inline fallback. See the
    2026-05-20 audit ADR for the rationale (seed-time-vs-fallback-time
    invariant intentional — audits touch the DB row only).
    """
    text = (prose or "").strip()
    if not text:
        return []

    if not llm_configured():
        return []

    system_prompt = _resolve_system(db)
    try:
        client = make_sync_client(
            timeout=sdk_timeout(connect=5.0, read=20.0, write=5.0, pool=5.0),
        )
        logical = bypass_model(db, "role_summary_restructurer", RESTRUCTURER_MODEL)
        resolved = resolve_model(logical)
        started = time.monotonic()
        msg = client.messages.create(
            model=resolved,
            system=system_prompt,
            messages=[{"role": "user", "content": _wrap_pasted("role_prose", text[:4000])}],
            **request_options(resolved, None, 400, explicit_off=False),
        )
        record_bypass_usage(account_id, "role_summary_restructurer", logical, msg, started)
        raw = response_text(msg) or "{}"
        data = _extract_json(raw)
        bullets = data.get("bullets") or []
        if not isinstance(bullets, list):
            return []
        cleaned: list[str] = []
        for b in bullets:
            if not isinstance(b, str):
                continue
            s = b.strip().lstrip("-•*").strip()
            if s:
                cleaned.append(_truncate_bullet(s))
        return cleaned[:6]
    except Exception:
        log.warning("role_summary_restructurer failed (non-critical)", exc_info=True)
        return []
