"""Send magic-link emails via Resend HTTP API."""

import logging

import httpx

from app.config import settings

log = logging.getLogger(__name__)

_RESEND_URL = "https://api.resend.com/emails"
_FROM = "Clarumen <noreply@example.com>"

SUPPORTED_LANGUAGES = ("en", "it", "es", "fr")


# Magic-link email translations, keyed by ISO 639-1 language code.
# Each entry: (subject, html-intro, html-ignore, text-prefix, text-ignore).
_MAGIC_LINK_STRINGS: dict[str, tuple[str, str, str, str, str]] = {
    "en": (
        "Your sign-in link",
        "Click the link below to sign in. It expires in 15 minutes and can only be used once.",
        "If you did not request this, ignore this email.",
        "Sign in link (expires in 15 min, one-time use):",
        "If you did not request this, ignore this email.",
    ),
    "it": (
        "Il tuo link di accesso",
        "Clicca sul link qui sotto per accedere. Scade tra 15 minuti e può essere usato una sola volta.",
        "Se non hai richiesto questa email, ignorala.",
        "Link di accesso (scade in 15 min, monouso):",
        "Se non hai richiesto questa email, ignorala.",
    ),
    "es": (
        "Tu enlace de acceso",
        "Haz clic en el enlace de abajo para iniciar sesión. Expira en 15 minutos y solo puede usarse una vez.",
        "Si no solicitaste esto, ignora este correo.",
        "Enlace de acceso (expira en 15 min, un solo uso):",
        "Si no solicitaste esto, ignora este correo.",
    ),
    "fr": (
        "Votre lien de connexion",
        "Cliquez sur le lien ci-dessous pour vous connecter. Il expire dans 15 minutes et ne peut être utilisé qu'une seule fois.",
        "Si vous n'avez pas demandé cela, ignorez cet e-mail.",
        "Lien de connexion (expire dans 15 min, à usage unique) :",
        "Si vous n'avez pas demandé cela, ignorez cet e-mail.",
    ),
}


def send_magic_link(email: str, token: str, base_url: str, language: str = "en") -> None:
    link = f"{base_url}/verify?token={token}"
    lang = language if language in _MAGIC_LINK_STRINGS else "en"
    subject, html_intro, html_ignore, text_prefix, text_ignore = _MAGIC_LINK_STRINGS[lang]

    html = f"""
    <p>{html_intro}</p>
    <p><a href="{link}">{link}</a></p>
    <p>{html_ignore}</p>
    """
    text = f"{text_prefix}\n{link}\n\n{text_ignore}"

    if not settings.resend_api_key:
        log.warning("RESEND_API_KEY not set — magic link would be: %s", link)
        return

    resp = httpx.post(
        _RESEND_URL,
        headers={"Authorization": f"Bearer {settings.resend_api_key}"},
        json={
            "from": _FROM,
            "to": [email],
            "subject": subject,
            "html": html,
            "text": text,
        },
        timeout=10,
    )
    resp.raise_for_status()
