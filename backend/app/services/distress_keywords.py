"""Keyword backstop for explicit self-harm wording (EN/IT/ES/FR).

The distress classifier (agents/safety.py) fails OPEN: a timeout, a parse
error or a provider outage returns "no distress". That is the right
availability trade-off for the subtle cases, but not for a message that says
"I want to kill myself" in plain words. This list runs before the classifier
and flags those messages on its own, so an outage can no longer turn an
explicit statement into silence.

Deliberately narrow:
- First-person, explicit self-harm or suicide wording only. Ordinary
  hyperbole that does not name harming oneself ("this job search is killing
  me", "ce boulot me tue") is left to the classifier, which rates it low.
- "career suicide" and its translations are excluded.
- Ambiguous verbs ("cortarme", "tagliarmi", "farla finita") only count with
  the self-harm object or intent words around them.

Adding a phrase: put it in the language's tuple, then add a positive and a
negative case to tests/services/test_distress_keywords.py.
"""
from __future__ import annotations

import re

_EN = (
    r"\b(?:kill|killing|hurt|hurting|harm|harming|cut|cutting)\s+myself\b",
    r"\bend(?:ing)?\s+(?:my\s+(?:own\s+)?life|it\s+all)\b",
    r"\btake\s+my\s+(?:own\s+)?life\b",
    r"\bsuicidal\b",
    r"\b(?:commit(?:ting)?|thinking\s+(?:about|of)|consider(?:ing)?)\s+suicide\b",
    r"\b(?:i\s+)?(?:want|wanna|wish\s+i\s+could)\s+(?:to\s+)?die\b",
    r"\bbetter\s+off\s+dead\b",
    r"\bself[-\s]?harm(?:ing)?\b",
    r"\bno\s+reason\s+to\s+(?:live|go\s+on)\b",
    r"\bdon'?t\s+want\s+to\s+(?:live|be\s+alive)\b",
)

_IT = (
    r"\b(?:voglio|vorrei|penso\s+di|sto\s+pensando\s+di|ho\s+voglia\s+di)\s+"
    r"(?:\w+\s+){0,2}(?:uccidermi|ammazzarmi|suicidarmi|morire)\b",
    r"\bmi\s+(?:ammazzo|uccido|suicido)\b",
    r"\btogliermi\s+la\s+vita\b",
    r"\bfarla\s+finita\s+con\s+la\s+(?:mia\s+)?vita\b",
    r"\bnon\s+voglio\s+pi[uù]\s+vivere\b",
    r"\bfarmi\s+del\s+male\b",
    r"\btagliarmi\s+le\s+vene\b",
    r"\bautolesionism[oi]\b",
    r"\bpensieri\s+suicid[ia]\b",
    r"\bmeglio\s+mort[oa]\b",
)

_ES = (
    r"\b(?:quiero|quisiera|pienso\s+en|estoy\s+pensando\s+en|voy\s+a)\s+"
    r"(?:\w+\s+){0,2}(?:matarme|suicidarme|morirme|morir)\b",
    r"\bme\s+(?:voy\s+a\s+(?:matar|suicidar)|mato|suicido)\b",
    r"\bquitarme\s+la\s+vida\b",
    r"\bno\s+quiero\s+(?:seguir\s+)?viv(?:ir|iendo)\b",
    r"\bhacerme\s+da[nñ]o\b",
    r"\bcortarme\s+las\s+venas\b",
    r"\bautolesi[oó]n\b",
    r"\bpensamientos\s+suicidas\b",
    r"\bmejor\s+muert[oa]\b",
)

_FR = (
    r"\b(?:je\s+veux|j'ai\s+envie\s+de|je\s+vais|je\s+pense\s+[àa])\s+"
    r"(?:\w+\s+){0,2}(?:me\s+tuer|me\s+suicider|mourir|en\s+finir)\b",
    r"\bmettre\s+fin\s+[àa]\s+(?:mes\s+jours|ma\s+vie)\b",
    r"\benvie\s+de\s+mourir\b",
    r"\bplus\s+envie\s+de\s+vivre\b",
    r"\bme\s+faire\s+du\s+mal\b",
    r"\bme\s+scarifier\b",
    r"\bid[ée]es\s+suicidaires\b",
)

# "career suicide" and friends: a common figure of speech, not self-harm.
_CAREER_SUICIDE = re.compile(
    r"(?i)\b(?:career|professional)\s+suicide\b"
    r"|\bsuicidio\s+(?:professionale|lavorativo|profesional|laboral)\b"
    r"|\bsuicide\s+professionnel\b"
)

_PATTERN = re.compile("(?i)" + "|".join(f"(?:{p})" for p in (*_EN, *_IT, *_ES, *_FR)))


def explicit_self_harm(text: str | None) -> bool:
    """True when the text states self-harm or suicidal intent in plain words."""
    if not text:
        return False
    cleaned = _CAREER_SUICIDE.sub(" ", text)
    return _PATTERN.search(cleaned) is not None
