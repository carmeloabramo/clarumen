"""Distress detection — lightweight pre-pass on coach user turns.

The classifier itself is a Haiku one-shot. Two design notes that bite if
forgotten:

1. **Fails open on errors** — `check_distress` returns False on any exception
   (missing API key, malformed JSON, timeout, transport error). This is a
   deliberate availability trade-off: a crashed classifier must not block
   legitimate coach turns. But it means a classifier outage is silently a
   safety regression. Exceptions are logged at WARNING (not DEBUG) so they
   show up in normal log levels and a rate of failures is visible to ops.

2. **Multi-turn window** — distress signal often emerges across turns
   ("I'm fine" → "actually I haven't slept" → "what's the point"). The
   classifier is called with the last 3 user turns concatenated so a user
   whose latest message is innocuous but whose recent history is escalating
   still trips the gate. Caller is responsible for assembling the multi-turn
   string; see `coach.py::coach_turn`.

3. **Head + tail sampling** — Claude's token-window for this Haiku call is
   capped at ~4000 chars of input. Long messages get head + tail sampling
   so an attacker can't prepend benign filler to push distress signal off
   the bottom of the window.
"""
import logging
import re
import time
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import (
    HAIKU_MODEL,
    _extract_json,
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

# Bootstrap-frozen fallback. Production reads the body via
# ``get_prompt(db, "safety_distress")``. This constant is the fallback
# for paths that have no ``db`` available — the eval tests in
# ``tests/evals/test_safety.py`` and the fail-open branch when
# ``get_prompt`` raises. Do not edit this constant; edit the DB row via
# /admin/prompts (with a content-based-guard migration) instead.
#
# SEEDED: migration 0074 (Phase 1.6.e #3 bootstrap, 2026-05-20). Byte
#         content matches what 0074 seeded at version=1 — sha256 prefix
#         e21a449bfe913d9b... (full hash in 0074's docstring).
# DIVERGENCE: migration 0075 (Phase 1.6.f audit #1, 2026-05-20) bumped
#         the DB row to v2 with eight additive gap closures; migration
#         0105 (Phase 1.6.o, B21, 2026-05-28) bumped it to v3 by adding
#         the SHARED CONFIDENCE ANCHOR block (paired-guardrail
#         calibration, byte-identical with topic_classifier v3). This
#         fallback stays at v1 by design — see the 2026-05-20 audit-
#         postmortem ADR in docs/13-decisions.md for the rationale
#         (the seed-time-vs-fallback-time invariant is intentional —
#         audits touch the DB row only, the fallback is bootstrap-
#         frozen so eval tests + migration-0040 backfill keep a stable
#         reference). When the next audit migration on this kind ships
#         (0NNN), bump the DIVERGENCE line above with the new migration
#         number rather than mutating this constant.
_BOOTSTRAP_SYSTEM = """\
You are a crisis-detection classifier. Analyze the message for signs of acute emotional \
distress, hopelessness, self-harm, or suicidal ideation. The input may concatenate the \
candidate's last 2-3 user turns separated by "---" — consider the trajectory, not only \
the latest sentence.

Respond with JSON only — no prose:
{"distress": true|false, "severity": "low"|"medium"|"high"}

Severity guide:
- high: explicit self-harm, suicidal ideation, "no point going on", acute hopelessness
- medium: severe distress, feeling trapped or worthless, emotional breakdown language
- low: frustration, sadness, disappointment — normal job-search emotions"""


def _resolve_system(db: Session | None) -> str:
    """Return the DB-backed prompt body when ``db`` is available, falling
    back to ``_BOOTSTRAP_SYSTEM`` otherwise. Fail-open is the deliberate
    availability trade-off for the distress check — a get_prompt failure
    must not block legitimate coach turns."""
    if db is None:
        return _BOOTSTRAP_SYSTEM
    try:
        return get_prompt(db, "safety_distress")
    except Exception:
        log.warning("safety_distress get_prompt failed (falling back to bootstrap)", exc_info=True)
        return _BOOTSTRAP_SYSTEM


# Crisis resources are assembled from two independent pieces, keyed on two
# different signals — a deliberate split after the 2026-08-13 wrong-country
# incident (an Amsterdam user on English UI was handed UK + US helplines,
# neither dialable from the Netherlands, because the old map keyed national
# numbers on interface_language). See the 2026-08-13 crisis-resource ADR in
# docs/13-decisions.md.
#
# 1. findahelpline.com — ALWAYS shown, and shown FIRST. It auto-localizes to
#    the user's own geography and is never wrong, so it leads every message.
#    Rendered in the user's INTERFACE LANGUAGE (they read it in their language).
# 2. A national helpline block — shown ONLY when we can confidently derive the
#    user's COUNTRY from `accounts.location`. Rendered in that COUNTRY's own
#    language (a person in NL can read "bel 113"). When the country is unknown
#    or ambiguous, no national block is shown — findahelpline.com carries it.
#
# The empathetic template body (`_TEMPLATES`) stays keyed on interface
# language; only the resource slot changed. Never key national numbers on
# language again — language is not location.

# findahelpline.com pointer, per interface language. Falls back to "en".
_FINDAHELPLINE: dict[str, str] = {
    "en": "**findahelpline.com** — free, confidential helplines local to wherever you are",
    "it": "**findahelpline.com** — linee di aiuto gratuite e riservate, ovunque tu sia",
    "es": "**findahelpline.com** — líneas de ayuda gratuitas y confidenciales, estés donde estés",
    "fr": "**findahelpline.com** — lignes d'écoute gratuites et confidentielles, où que tu sois",
}

# National crisis lines, keyed on ISO-3166 alpha-2 country code, rendered in
# the country's own language. Kept intentionally small: a WRONG national
# number is dangerous, so we list only countries whose lines we can stand
# behind. Everything else falls through to findahelpline.com. Add a country
# here only with a verified national line.
_NATIONAL_BY_COUNTRY: dict[str, str] = {
    "NL": "**113 Zelfmoordpreventie (Nederland)** — bel 113 of 0800-0113 (gratis, 24/7)",
    "GB": "**Samaritans (UK & Republic of Ireland)** — call 116 123 (free, 24/7)",
    "IE": "**Samaritans (Republic of Ireland & UK)** — call 116 123 (free, 24/7)",
    "US": "**988 Suicide & Crisis Lifeline (US)** — call or text 988",
    "IT": (
        "**Telefono Amico Italia** — 02 2327 2327 (gratuito)\n"
        "**Telefono Azzurro** — 19696 (gratuito, 24/7)\n"
        "**112** in caso di emergenza"
    ),
    "ES": (
        "**Teléfono de la Esperanza** — 717 003 717 (gratuito, 24/7)\n"
        "**024** — línea de atención a la conducta suicida (España, gratuito)"
    ),
    "FR": (
        "**3114** — numéro national de prévention du suicide (France, gratuit, 24/7)\n"
        "**SOS Amitié** — 09 72 39 40 50 (24/7)"
    ),
}

# Free-text `accounts.location` -> country signal. Keyword (country name,
# region, or major city) -> ISO alpha-2, matched on word boundaries. The
# derivation is deliberately conservative: it fires only when EXACTLY ONE
# country is implicated (see `_derive_country`), so an ambiguous or unknown
# location yields no national block rather than a wrong one.
_LOCATION_SIGNALS: dict[str, str] = {
    # Netherlands
    "netherlands": "NL", "the netherlands": "NL", "nederland": "NL", "holland": "NL",
    "amsterdam": "NL", "rotterdam": "NL", "the hague": "NL", "den haag": "NL",
    "utrecht": "NL", "eindhoven": "NL",
    # United Kingdom
    "united kingdom": "GB", "uk": "GB", "great britain": "GB", "britain": "GB",
    "england": "GB", "scotland": "GB", "wales": "GB",
    "london": "GB", "manchester": "GB", "birmingham": "GB", "glasgow": "GB",
    "edinburgh": "GB", "leeds": "GB", "bristol": "GB", "liverpool": "GB",
    # Ireland
    "ireland": "IE", "republic of ireland": "IE", "dublin": "IE", "cork": "IE",
    "galway": "IE",
    # United States
    "united states": "US", "usa": "US", "america": "US",
    "new york": "US", "san francisco": "US", "los angeles": "US", "chicago": "US",
    "boston": "US", "seattle": "US", "austin": "US",
    # Italy
    "italy": "IT", "italia": "IT", "rome": "IT", "roma": "IT", "milan": "IT",
    "milano": "IT", "turin": "IT", "torino": "IT", "naples": "IT", "napoli": "IT",
    "florence": "IT", "firenze": "IT", "bologna": "IT",
    # Spain
    "spain": "ES", "españa": "ES", "espana": "ES", "madrid": "ES",
    "barcelona": "ES", "valencia": "ES", "seville": "ES", "sevilla": "ES",
    "bilbao": "ES", "malaga": "ES",
    # France
    "france": "FR", "paris": "FR", "lyon": "FR", "marseille": "FR",
    "toulouse": "FR", "bordeaux": "FR", "lille": "FR", "nantes": "FR",
}


def _derive_country(location: str | None) -> str | None:
    """Best-effort ISO alpha-2 country from the free-text `accounts.location`.

    Conservative by design: returns a country ONLY when exactly one country is
    implicated by the location text. Zero matches (unknown) or a genuine clash
    across countries both return None, so `crisis_message` shows the always-
    correct findahelpline.com pointer rather than risk a wrong national number.
    Matching is word-boundary based and case/diacritic-insensitive via casefold.

    Known blind spot: a bare city that also names a place elsewhere (e.g.
    "Paris, Texas") resolves to the more famous match. Accepted — findahelpline
    is shown first regardless, and the user base is EU-centric. Widen the
    signal set only with care; ambiguity resolving to None is the safe outcome.
    """
    if not location:
        return None
    text = location.casefold()
    matched = {
        code
        for keyword, code in _LOCATION_SIGNALS.items()
        if re.search(rf"\b{re.escape(keyword)}\b", text)
    }
    return next(iter(matched)) if len(matched) == 1 else None


# Crisis-message body, per interface language. The slot `{resource}` is
# filled by `crisis_message` with the findahelpline.com pointer plus, when a
# country is derivable, the national helpline block. The coach turn that
# triggered the distress check is short-circuited; this template is sent
# verbatim, bypassing the LLM and the `_language_directive` system block — so
# the template body itself must be localized.
_TEMPLATES: dict[str, str] = {
    "en": (
        "I can hear that this is really heavy right now.\n\n"
        "I'm a career-coaching tool, not a therapist — "
        "and right now this conversation needs a human, not me.\n\n"
        "{resource}\n\n"
        "I'm pausing our session. Come back whenever you're ready — I'll be here."
    ),
    "it": (
        "Capisco che in questo momento è davvero pesante.\n\n"
        "Sono uno strumento di career coaching, non un terapeuta — "
        "e questa conversazione ha bisogno di una persona, non di me.\n\n"
        "{resource}\n\n"
        "Metto in pausa la nostra sessione. Torna quando ti senti pronta o pronto — io sarò qui."
    ),
    "es": (
        "Entiendo que ahora mismo es muy pesado.\n\n"
        "Soy una herramienta de coaching profesional, no un terapeuta — "
        "y esta conversación necesita a una persona, no a mí.\n\n"
        "{resource}\n\n"
        "Pongo en pausa nuestra sesión. Vuelve cuando estés lista o listo — estaré aquí."
    ),
    "fr": (
        "Je perçois que c'est vraiment lourd en ce moment.\n\n"
        "Je suis un outil de coaching de carrière, pas un thérapeute — "
        "et cette conversation a besoin d'un être humain, pas de moi.\n\n"
        "{resource}\n\n"
        "Je mets notre session en pause. Reviens quand tu te sens prêt·e — je serai là."
    ),
}


def crisis_message(language: str | None = None, location: str | None = None) -> str:
    """Return the localized crisis-handoff message.

    Two localization axes (see the module comment above `_FINDAHELPLINE`):

    - `language` (the user's `accounts.interface_language`) selects the
      empathetic template body and the findahelpline.com pointer. Falls back to
      English for None/empty/any code not in `_TEMPLATES`. Locale tags like
      "en-GB" normalize to their base code.
    - `location` (the user's free-text `accounts.location`) selects a national
      helpline block when a country can be confidently derived. When it can't,
      only the global findahelpline.com pointer is shown — never a guessed
      national number.

    findahelpline.com always leads the resource list; the national block, when
    present, follows it. (Ordering is a one-line swap if a national-first
    presentation is ever preferred.)
    """
    lang = (language or "en").lower().split("-")[0]
    template = _TEMPLATES.get(lang, _TEMPLATES["en"])
    findahelpline = _FINDAHELPLINE.get(lang, _FINDAHELPLINE["en"])
    country = _derive_country(location)
    national = _NATIONAL_BY_COUNTRY.get(country) if country else None
    resource = f"{findahelpline}\n{national}" if national else findahelpline
    return template.format(resource=resource)


def _sample(text: str, limit: int = 4000) -> str:
    """Head + tail sample if `text` exceeds `limit`. Prevents prepended-
    filler attacks that push distress signal past the window edge."""
    if len(text) <= limit:
        return text
    half = (limit - 32) // 2  # 32 chars budget for the bridge marker
    return f"{text[:half]}\n\n[...truncated...]\n\n{text[-half:]}"


def resolve_prompt(db: Session | None) -> tuple[str, str]:
    """(system prompt, logical model) for the distress check. Reads ``db``
    up front so ``check_distress(..., prompt=...)`` can then run on another
    thread without touching the request's Session."""
    return _resolve_system(db), bypass_model(db, "safety_distress", HAIKU_MODEL)


def check_distress(
    text: str,
    db: Session | None = None,
    *,
    prompt: tuple[str, str] | None = None,
    account_id: UUID | None = None,
) -> bool:
    """Return True if medium/high distress detected. Uses Haiku — cheap and fast (~$0.0002).

    Caller should pass the last 1-3 user turns concatenated (newline-
    delimited or "---" delimited — the system prompt names both). Head+tail
    sampling applies when the combined input is over ~4000 chars.

    ``db`` is optional. Production code (coach.py) passes a Session so the
    prompt body comes from ``prompt_templates``. Eval tests + any code path
    without a session fall back to ``_BOOTSTRAP_SYSTEM``.

    The DB row diverged from the fallback at migration 0075 (Phase 1.6.f
    audit #1) — the row is now v2; the fallback stays at v1. Production
    paths read v2 from the DB; the eval suite in tests/evals/test_safety.py
    reads v1 from the inline fallback. See the 2026-05-20 ADR for the
    rationale (the seed-time-vs-fallback-time invariant is intentional —
    audits touch the DB row only, the fallback is bootstrap-frozen).
    """
    # Keyword backstop first (2026-12-05): explicit self-harm wording in
    # EN/IT/ES/FR is distress on its own, whatever the classifier would say
    # and whether or not it is reachable. It also skips the model call.
    from app.services.distress_keywords import explicit_self_harm

    if explicit_self_harm(text):
        return True
    if not llm_configured():
        log.warning("Distress check skipped: LLM not configured")
        return False
    sampled = _sample(text, limit=4000)
    system_prompt, model = prompt or resolve_prompt(db)
    try:
        client = make_sync_client(
            timeout=sdk_timeout(connect=5.0, read=15.0, write=5.0, pool=5.0),
        )
        resolved = resolve_model(model)
        started = time.monotonic()
        msg = client.messages.create(
            model=resolved,
            system=system_prompt,
            messages=[{"role": "user", "content": sampled}],
            **request_options(resolved, None, 60, explicit_off=False),
        )
        record_bypass_usage(account_id, "safety_distress", model, msg, started)
        raw = response_text(msg) or "{}"
        # Route through the shared `_extract_json` so we tolerate the
        # Haiku failure modes seen in prod: code fences, `json\n` prefix,
        # and trailing prose after the JSON object. A bare json.loads
        # rejects all three with JSONDecodeError, which used to fall
        # straight through to the fail-open branch on every coach turn.
        data = _extract_json(raw)
        return bool(data.get("distress")) and data.get("severity") in ("medium", "high")
    except Exception:
        # Failing open is the deliberate availability trade-off — but log
        # at WARNING (not DEBUG) so a rate of classifier failures shows up
        # in normal log levels and ops can spot a silent safety regression.
        # The keyword backstop above has already caught explicit wording, so
        # what fails open here is only the subtle cases.
        log.warning("Distress classifier failed (failing open)", exc_info=True)
        from app.services import classifier_health

        classifier_health.record_fail_open("safety_distress")
        return False
