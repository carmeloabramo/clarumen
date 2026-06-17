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
import os

import httpx
from anthropic import Anthropic
from sqlalchemy.orm import Session

from app.agents import HAIKU_MODEL, _extract_json, get_prompt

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


# Per-interface-language crisis resources. The map is keyed on the user's
# `accounts.interface_language` (en/it/es/fr) rather than country because
# language is the proxy we have — someone using IT UI in Spain still gets
# IT-language resources, which is the right hierarchy ("read it" > "call it").
# All entries name the country in brackets so the user knows whether the
# number is dialable from where they are; findahelpline.com is the global
# fallback woven into each.
_RESOURCES: dict[str, str] = {
    "en": (
        "**Samaritans (UK & Republic of Ireland)** — call 116 123 (free, 24/7)\n"
        "**988 Suicide & Crisis Lifeline (US)** — call or text 988\n"
        "**findahelpline.com** — free multilingual list of local helplines wherever you are"
    ),
    "it": (
        "**Telefono Amico Italia** — 02 2327 2327 (gratuito)\n"
        "**Telefono Azzurro** — 19696 (gratuito, 24/7)\n"
        "**112** in caso di emergenza\n"
        "**findahelpline.com** — elenco multilingue di linee di aiuto locali"
    ),
    "es": (
        "**Teléfono de la Esperanza** — 717 003 717 (gratuito, 24/7)\n"
        "**024** — línea de atención a la conducta suicida (España, gratuito)\n"
        "**findahelpline.com** — listado multilingüe de líneas de ayuda locales"
    ),
    "fr": (
        "**3114** — numéro national de prévention du suicide (France, gratuit, 24/7)\n"
        "**SOS Amitié** — 09 72 39 40 50 (24/7)\n"
        "**findahelpline.com** — liste multilingue de lignes d'écoute locales"
    ),
}
_DEFAULT_RESOURCE = (
    "**findahelpline.com** — free multilingual list of crisis resources wherever you are"
)


# Crisis-message body, per interface language. The slot `{resource}` is
# filled by `crisis_message` with the matching `_RESOURCES` entry. The
# coach turn that triggered the distress check is short-circuited; this
# template is sent verbatim, bypassing the LLM and the `_language_directive`
# system block — so the template body itself must be localized.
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


def crisis_message(language: str | None = None) -> str:
    """Return the localized crisis-handoff message for the user's interface
    language. Falls back to English + the multilingual findahelpline.com
    pointer for None, empty string, or any language code not in `_TEMPLATES`
    (e.g. "de", "pt", "nl" — covered by findahelpline.com as the global
    fallback). Locale tags like "en-GB" are normalized to their base code."""
    lang = (language or "en").lower().split("-")[0]
    template = _TEMPLATES.get(lang, _TEMPLATES["en"])
    resource = _RESOURCES.get(lang, _DEFAULT_RESOURCE)
    return template.format(resource=resource)


def _sample(text: str, limit: int = 4000) -> str:
    """Head + tail sample if `text` exceeds `limit`. Prevents prepended-
    filler attacks that push distress signal past the window edge."""
    if len(text) <= limit:
        return text
    half = (limit - 32) // 2  # 32 chars budget for the bridge marker
    return f"{text[:half]}\n\n[...truncated...]\n\n{text[-half:]}"


def check_distress(text: str, db: Session | None = None) -> bool:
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
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        log.warning("Distress check skipped: ANTHROPIC_API_KEY missing")
        return False
    sampled = _sample(text, limit=4000)
    system_prompt = _resolve_system(db)
    try:
        client = Anthropic(
            api_key=api_key,
            timeout=httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0),
        )
        msg = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=60,
            system=system_prompt,
            messages=[{"role": "user", "content": sampled}],
        )
        raw = msg.content[0].text if msg.content else "{}"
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
        log.warning("Distress classifier failed (failing open)", exc_info=True)
        from app.services import classifier_health

        classifier_health.record_fail_open("safety_distress")
        return False
