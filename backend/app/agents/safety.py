"""Distress detection — lightweight pre-pass on coach user turns."""
import json
import logging
import os

import httpx
from anthropic import Anthropic

log = logging.getLogger(__name__)

_SYSTEM = """\
You are a crisis-detection classifier. Analyze the message for signs of acute emotional \
distress, hopelessness, self-harm, or suicidal ideation.

Respond with JSON only — no prose:
{"distress": true|false, "severity": "low"|"medium"|"high"}

Severity guide:
- high: explicit self-harm, suicidal ideation, "no point going on", acute hopelessness
- medium: severe distress, feeling trapped or worthless, emotional breakdown language
- low: frustration, sadness, disappointment — normal job-search emotions"""

_RESOURCES: dict[str, str] = {
    "NL": "**113 Zelfmoordpreventie** — bel of chat op 113.nl (24/7, gratis)",
    "IT": "**Telefono Amico** 02 2327 2327 · **Telefono Azzurro** 19696",
    "GB": "**Samaritans** 116 123 (24/7, free)",
    "US": "**988 Suicide & Crisis Lifeline** — call or text 988",
}
_DEFAULT_RESOURCE = "**findahelpline.com** — free multilingual crisis resources"

_CRISIS_TEMPLATE = """\
I can hear that this is really heavy right now.

I'm a career-coaching tool, not a therapist — and right now this conversation needs a \
human, not me.

{resource}

I'm pausing our session. Come back whenever you're ready — I'll be here."""


def crisis_message(country_hint: str | None = None) -> str:
    resource = _RESOURCES.get((country_hint or "").upper(), _DEFAULT_RESOURCE)
    return _CRISIS_TEMPLATE.format(resource=resource)


def check_distress(text: str) -> bool:
    """Return True if medium/high distress detected. Uses Haiku — cheap and fast (~$0.0002)."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        return False
    try:
        client = Anthropic(
            api_key=api_key,
            timeout=httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0),
        )
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=60,
            system=_SYSTEM,
            messages=[{"role": "user", "content": text[:1000]}],
        )
        raw = msg.content[0].text if msg.content else "{}"
        data = json.loads(raw)
        return bool(data.get("distress")) and data.get("severity") in ("medium", "high")
    except Exception:
        log.debug("Distress check failed (non-critical)", exc_info=True)
        return False
