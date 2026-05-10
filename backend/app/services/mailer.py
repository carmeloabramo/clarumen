"""Send magic-link emails via Resend HTTP API."""

import logging

import httpx

from app.config import settings

log = logging.getLogger(__name__)

_RESEND_URL = "https://api.resend.com/emails"
_FROM = "Job Applier <noreply@jobapplier.app>"


def send_magic_link(email: str, token: str, base_url: str) -> None:
    link = f"{base_url}/verify?token={token}"
    html = f"""
    <p>Click the link below to sign in. It expires in 15 minutes and can only be used once.</p>
    <p><a href="{link}">{link}</a></p>
    <p>If you did not request this, ignore this email.</p>
    """
    text = f"Sign in link (expires in 15 min, one-time use):\n{link}\n\nIf you did not request this, ignore this email."

    if not settings.resend_api_key:
        log.warning("RESEND_API_KEY not set — magic link would be: %s", link)
        return

    resp = httpx.post(
        _RESEND_URL,
        headers={"Authorization": f"Bearer {settings.resend_api_key}"},
        json={
            "from": _FROM,
            "to": [email],
            "subject": "Your sign-in link",
            "html": html,
            "text": text,
        },
        timeout=10,
    )
    resp.raise_for_status()
