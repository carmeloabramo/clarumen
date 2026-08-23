"""Send magic-link emails via Resend HTTP API."""

import logging
from html import escape

import httpx

from app.config import settings

log = logging.getLogger(__name__)

_RESEND_URL = "https://api.resend.com/emails"
# Envelope-from is env-driven (settings.mail_from) so the verified Resend
# sender can change per environment without a code edit — read at call time,
# not import, so tests/overrides take effect.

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
        "Clicca sul link qui sotto per accedere. "
        "Scade tra 15 minuti e può essere usato una sola volta.",
        "Se non hai richiesto questa email, ignorala.",
        "Link di accesso (scade in 15 min, monouso):",
        "Se non hai richiesto questa email, ignorala.",
    ),
    "es": (
        "Tu enlace de acceso",
        "Haz clic en el enlace de abajo para iniciar sesión. "
        "Expira en 15 minutos y solo puede usarse una vez.",
        "Si no solicitaste esto, ignora este correo.",
        "Enlace de acceso (expira en 15 min, un solo uso):",
        "Si no solicitaste esto, ignora este correo.",
    ),
    "fr": (
        "Votre lien de connexion",
        "Cliquez sur le lien ci-dessous pour vous connecter. "
        "Il expire dans 15 minutes et ne peut être utilisé qu'une seule fois.",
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
            "from": settings.mail_from,
            "to": [email],
            "subject": subject,
            "html": html,
            "text": text,
        },
        timeout=10,
    )
    resp.raise_for_status()


def _send(to: str, subject: str, html: str, text: str, *, what: str) -> None:
    """Thin Resend POST shared by the transactional senders below."""
    if not settings.resend_api_key:
        log.warning("RESEND_API_KEY not set — %s email to %s suppressed", what, to)
        return
    resp = httpx.post(
        _RESEND_URL,
        headers={"Authorization": f"Bearer {settings.resend_api_key}"},
        json={
            "from": settings.mail_from,
            "to": [to],
            "subject": subject,
            "html": html,
            "text": text,
        },
        timeout=10,
    )
    resp.raise_for_status()


# (subject, intro, ignore) for the change-email verify mail sent to the NEW address.
_EMAIL_CHANGE_VERIFY: dict[str, tuple[str, str, str]] = {
    "en": (
        "Confirm your new email",
        "Click the link below to confirm this as the new sign-in email for your Clarumen "
        "account. It expires in 15 minutes and can only be used once.",
        "If you did not request this change, ignore this email — your account is unchanged.",
    ),
    "it": (
        "Conferma la tua nuova email",
        "Clicca sul link qui sotto per confermare questa come nuova email di accesso al tuo "
        "account Clarumen. Scade tra 15 minuti e può essere usato una sola volta.",
        "Se non hai richiesto questa modifica, ignora questa email — "
        "il tuo account resta invariato.",
    ),
    "es": (
        "Confirma tu nuevo correo",
        "Haz clic en el enlace de abajo para confirmar este como el nuevo correo de acceso de "
        "tu cuenta de Clarumen. Expira en 15 minutos y solo puede usarse una vez.",
        "Si no solicitaste este cambio, ignora este correo — tu cuenta no se modifica.",
    ),
    "fr": (
        "Confirmez votre nouvel e-mail",
        "Cliquez sur le lien ci-dessous pour confirmer cette adresse comme nouvel e-mail de "
        "connexion de votre compte Clarumen. "
        "Il expire dans 15 minutes et ne peut être utilisé qu'une seule fois.",
        "Si vous n'avez pas demandé ce changement, ignorez cet e-mail — "
        "votre compte reste inchangé.",
    ),
}

# (subject, body) for the heads-up sent to the OLD address.
_EMAIL_CHANGE_NOTICE: dict[str, tuple[str, str]] = {
    "en": (
        "A change of email was requested",
        "Someone requested changing the sign-in email on your Clarumen account to {new}. "
        "If this was you, confirm via the link sent to the new address. "
        "If not, your account is still safe — but reply to this email so we can help.",
    ),
    "it": (
        "Richiesta di cambio email",
        "È stato richiesto di cambiare l'email di accesso del tuo account Clarumen in {new}. "
        "Se sei stato tu, conferma tramite il link inviato al nuovo indirizzo. "
        "In caso contrario il tuo account è ancora al sicuro — "
        "ma rispondi a questa email così possiamo aiutarti.",
    ),
    "es": (
        "Se solicitó un cambio de correo",
        "Se solicitó cambiar el correo de acceso de tu cuenta de Clarumen a {new}. "
        "Si fuiste tú, confírmalo con el enlace enviado a la nueva dirección. "
        "Si no, tu cuenta sigue segura — "
        "pero responde a este correo para que podamos ayudarte.",
    ),
    "fr": (
        "Une demande de changement d'e-mail a été faite",
        "Une demande de changement de l'e-mail de connexion de votre compte Clarumen vers "
        "{new} a été faite. Si c'était vous, confirmez via le lien envoyé à la nouvelle "
        "adresse. Sinon, votre compte reste protégé — "
        "mais répondez à cet e-mail pour que nous puissions vous aider.",
    ),
}


# (subject, intro, detail-labels, reassure) for the new-device sign-in notice.
# Sent to the account email on a login from a device/browser we haven't seen
# before. Turns a silent account takeover into something the owner can catch.
_NEW_DEVICE_LOGIN: dict[str, tuple[str, str, str, str, str]] = {
    "en": (
        "New sign-in to your Clarumen account",
        "Your Clarumen account was just signed in to from a device we haven't seen before.",
        "Device",
        "When",
        "If this was you, you can ignore this email. If not, open Clarumen, go to "
        "Settings → Active sessions and choose “Sign out everywhere”, then reply "
        "to this email so we can help.",
    ),
    "it": (
        "Nuovo accesso al tuo account Clarumen",
        "Il tuo account Clarumen è stato usato per accedere da un dispositivo che non "
        "abbiamo mai visto prima.",
        "Dispositivo",
        "Quando",
        "Se sei stato tu, ignora questa email. In caso contrario, apri Clarumen, vai su "
        "Impostazioni → Sessioni attive e scegli “Esci ovunque”, poi rispondi a "
        "questa email così possiamo aiutarti.",
    ),
    "es": (
        "Nuevo inicio de sesión en tu cuenta de Clarumen",
        "Se acaba de iniciar sesión en tu cuenta de Clarumen desde un dispositivo que no "
        "habíamos visto antes.",
        "Dispositivo",
        "Cuándo",
        "Si fuiste tú, ignora este correo. Si no, abre Clarumen, ve a Ajustes → "
        "Sesiones activas y elige “Cerrar sesión en todas partes”, luego responde "
        "a este correo para que podamos ayudarte.",
    ),
    "fr": (
        "Nouvelle connexion à votre compte Clarumen",
        "Une connexion à votre compte Clarumen vient d'avoir lieu depuis un appareil que "
        "nous n'avions jamais vu.",
        "Appareil",
        "Quand",
        "Si c'était vous, ignorez cet e-mail. Sinon, ouvrez Clarumen, allez dans "
        "Paramètres → Sessions actives et choisissez « Se déconnecter "
        "partout », puis répondez à cet e-mail pour que nous puissions vous aider.",
    ),
}


def send_new_device_login(
    email: str, *, device: str | None, when: str, language: str = "en"
) -> None:
    """Notify the account owner of a sign-in from an unseen device."""
    lang = language if language in _NEW_DEVICE_LOGIN else "en"
    subject, intro, device_label, when_label, reassure = _NEW_DEVICE_LOGIN[lang]
    # Cap the raw User-Agent so the email shows a readable hint, not a 200-char
    # token string.
    device_str = (device or "unknown")[:120]
    html = (
        f"<p>{intro}</p>"
        f"<p><strong>{device_label}:</strong> {device_str}<br>"
        f"<strong>{when_label}:</strong> {when}</p>"
        f"<p>{reassure}</p>"
    )
    text = f"{intro}\n\n{device_label}: {device_str}\n{when_label}: {when}\n\n{reassure}"
    _send(email, subject, html, text, what="new-device-login")


def send_email_change_verify(
    new_email: str, token: str, base_url: str, language: str = "en"
) -> None:
    """Verify link to the NEW address — clicking it proves ownership."""
    link = f"{base_url}/verify-email-change?token={token}"
    lang = language if language in _EMAIL_CHANGE_VERIFY else "en"
    subject, intro, ignore = _EMAIL_CHANGE_VERIFY[lang]
    html = f"<p>{intro}</p><p><a href=\"{link}\">{link}</a></p><p>{ignore}</p>"
    text = f"{intro}\n{link}\n\n{ignore}"
    _send(new_email, subject, html, text, what="email-change-verify")


def send_email_change_notice(old_email: str, new_email: str, language: str = "en") -> None:
    """Heads-up to the OLD address that a change was requested."""
    lang = language if language in _EMAIL_CHANGE_NOTICE else "en"
    subject, body = _EMAIL_CHANGE_NOTICE[lang]
    body = body.format(new=new_email)
    _send(old_email, subject, f"<p>{body}</p>", body, what="email-change-notice")


def send_access_request_notification(
    *, name: str | None, email: str, segment: str, message: str | None, source_page: str | None
) -> None:
    """Notify the founder of an inbound segment lead. Internal email (always
    English). No-ops with a warning when FOUNDER_EMAIL is unset — the lead is
    already persisted in access_requests, so a missing inbox never loses it."""
    to = settings.founder_email
    if not to:
        log.warning("FOUNDER_EMAIL not set — access-request from %s suppressed", email)
        return
    # `segment` is Pydantic-validated (Literal coach/company/contact/waitlist);
    # the other four are free-text from an unauthenticated form (`name` is
    # optional — the waitlist segment is email-only), so escape them before
    # they hit the founder's HTML mail client. The plain-text block needs no
    # escaping.
    display_name = name or "(no name given)"
    e_name, e_email = escape(display_name), escape(email)
    e_message = escape(message) if message else None
    e_source = escape(source_page) if source_page else None
    subject = f"New {segment} access request — Clarumen"
    msg_block = f"<p><strong>Message:</strong> {e_message}</p>" if e_message else ""
    body_html = (
        f"<p>A visitor requested access from the <strong>{segment}</strong> page"
        f"{f' ({e_source})' if e_source else ''}.</p>"
        f"<p><strong>Name:</strong> {e_name}<br>"
        f"<strong>Email:</strong> {e_email}</p>"
        f"{msg_block}"
    )
    text_lines = [
        f"New {segment} access request" + (f" ({source_page})" if source_page else ""),
        f"Name: {display_name}",
        f"Email: {email}",
    ]
    if message:
        text_lines += ["", f"Message: {message}"]
    _send(to, subject, body_html, "\n".join(text_lines), what="access-request")


def send_spend_anomaly_alert(
    *,
    account_id: str,
    trip_reason: str,
    s_1h_cents: int,
    s_24h_cents: int,
    daily_cap_cents: int,
    base_url: str,
) -> None:
    """Page the founder when `spend_anomaly` trips. Internal email (always
    English). No-ops with a warning when FOUNDER_EMAIL is unset — the
    `auth_events` row is already committed by the time this runs, so a missing
    inbox delays the page, it never loses the flag.

    **No PII.** `account_id` only, no email address — matching the discipline
    of the `auth_events.meta` payload this mirrors. The founder resolves the id
    in `/admin/moderation`; putting the account's email in an alert would make
    every future spend flag a small personal-data disclosure to an inbox.

    Rate limiting is inherited, not added here: `check_and_flag` debounces to
    one flag per account per hour, so this is bounded at 1 mail/account/hour by
    construction. Do not call it from anywhere without that property.
    """
    to = settings.founder_email
    if not to:
        log.warning(
            "FOUNDER_EMAIL not set — spend-anomaly page for account %s suppressed "
            "(the auth_events flag is still recorded)",
            account_id,
        )
        return

    # USD, not EUR. `agents/pricing.py` is denominated in US dollars per the
    # published Anthropic/Bedrock rates ("Opus 4.x = $5/$25 per 1M tokens"), so
    # `cost_cents` is USD cents and /admin/settings correctly labels the caps
    # "$". An earlier version of this mail said "EUR" — immaterial at $0.17,
    # not immaterial at $200, and wrong either way in a financial alert.
    def _usd(cents: int) -> str:
        return f"${cents / 100:.2f}"

    # Two trip reasons, two different stories — the generic "spend is high"
    # framing loses the distinction that actually drives the response.
    if trip_reason == "ratio":
        headline = "1-hour spend exceeded 3x the prior-23-hour average"
        # Scale-aware, deliberately. The ratio test is scale-free — $0.17 against
        # a $0.013/h baseline trips exactly as hard as $170 against $13/h — so
        # asserting "compromised session" on every firing is wrong most of the
        # time and trains the reader to discount the alert. State the shape, let
        # the numbers below carry the severity.
        reading = (
            "A burst relative to this account's own recent baseline. That shape "
            "is consistent with a compromised session, but it is also what "
            "ordinary heavy use looks like on a quiet account — check the "
            "absolute figures below before treating it as an incident."
        )
    elif trip_reason == "cap_50pct":
        headline = "24-hour spend passed 50% of the daily cap"
        reading = (
            "A slower burn that is still on track to hit the cap. Could be "
            "legitimate heavy use."
        )
    else:  # defensive — a new reason added to _should_flag without touching this
        headline = f"Spend anomaly ({trip_reason})"
        reading = "Unrecognised trip reason — check services/spend_anomaly.py."

    # `daily_cap_cents == 0` means "unlimited" to `budget.check`, which returns
    # early when both caps are <= 0 — i.e. there is no circuit breaker at all.
    # The previous copy asserted one was still protecting you, which was exactly
    # backwards: no cap is MORE urgent to surface, not less.
    capped = daily_cap_cents > 0
    if capped:
        breaker = (
            "The call that triggered this was <em>not</em> blocked — this detector "
            "flags, it does not gate. The budget circuit breaker still stops spend "
            "at the cap."
        )
        breaker_text = [
            "The triggering call was NOT blocked - this detector flags, it does not",
            "gate. The budget circuit breaker still stops spend at the cap.",
        ]
    else:
        breaker = (
            "<strong>&#9888; No daily cap is configured, so there is no spend ceiling "
            "at all.</strong> <code>budget.check</code> returns early when both the "
            "global and per-account limits are 0, which means nothing stops a runaway "
            "account today — and the cap-based half of this detector cannot fire "
            "either. Set a limit at Settings &rarr; LLM Budget."
        )
        breaker_text = [
            "WARNING: No daily cap is configured, so there is no spend ceiling at all.",
            "budget.check returns early when both limits are 0, so nothing stops a",
            "runaway account today, and the cap-based half of this detector cannot",
            "fire either. Set a limit at Settings -> LLM Budget.",
        ]

    subject = f"Spend anomaly: {trip_reason} — account {account_id[:8]}"
    admin_url = f"{base_url.rstrip('/')}/admin/moderation"
    body_html = (
        f"<p><strong>{escape(headline)}</strong></p>"
        f"<p>{escape(reading)}</p>"
        f"<p><strong>Account:</strong> <code>{escape(account_id)}</code><br>"
        f"<strong>Last 1h:</strong> {_usd(s_1h_cents)}<br>"
        f"<strong>Last 24h:</strong> {_usd(s_24h_cents)}<br>"
        f"<strong>Daily cap:</strong> "
        f"{_usd(daily_cap_cents) if capped else 'none (unlimited)'}</p>"
        f"<p>{breaker}</p>"
        f"<p>If this looks like a compromised session, revoke it from "
        f"<code>/auth/sessions</code>. Flag detail: "
        f'<a href="{escape(admin_url)}">{escape(admin_url)}</a></p>'
    )
    text = "\n".join(
        [
            headline,
            reading,
            "",
            f"Account:   {account_id}",
            f"Last 1h:   {_usd(s_1h_cents)}",
            f"Last 24h:  {_usd(s_24h_cents)}",
            f"Daily cap: {_usd(daily_cap_cents) if capped else 'none (unlimited)'}",
            "",
            *breaker_text,
            "",
            "If this looks like a compromised session, revoke it from /auth/sessions.",
            f"Flag detail: {admin_url}",
        ]
    )
    _send(to, subject, body_html, text, what="spend-anomaly")


_PAYMENT_FAILED = {
    "en": {
        "subject": "We couldn't take your payment — Clarumen",
        "line": "Your latest payment didn't go through, so your Pro features are paused.",
        "cta": "Update your payment method",
        "note": (
            "Nothing has been deleted. Everything you've written is still there "
            "and still exportable — only new AI actions are paused until the "
            "payment clears."
        ),
    },
    "it": {
        "subject": "Pagamento non riuscito — Clarumen",
        "line": (
            "L'ultimo pagamento non è andato a buon fine, quindi le funzioni Pro "
            "sono in pausa."
        ),
        "cta": "Aggiorna il metodo di pagamento",
        "note": (
            "Non è stato cancellato nulla. Tutto quello che hai scritto è ancora "
            "lì ed è ancora esportabile — sono in pausa solo le nuove azioni AI, "
            "finché il pagamento non va a buon fine."
        ),
    },
    "es": {
        "subject": "No pudimos procesar tu pago — Clarumen",
        "line": "Tu último pago no se completó, así que las funciones Pro están en pausa.",
        "cta": "Actualiza tu método de pago",
        "note": (
            "No se ha borrado nada. Todo lo que has escrito sigue ahí y se puede "
            "exportar — solo están en pausa las nuevas acciones de IA hasta que se "
            "complete el pago."
        ),
    },
    "fr": {
        "subject": "Nous n'avons pas pu encaisser votre paiement — Clarumen",
        "line": "Votre dernier paiement n'a pas abouti, vos fonctions Pro sont donc en pause.",
        "cta": "Mettre à jour votre moyen de paiement",
        "note": (
            "Rien n'a été supprimé. Tout ce que vous avez écrit est toujours là et "
            "reste exportable — seules les nouvelles actions IA sont en pause "
            "jusqu'au règlement."
        ),
    },
}


def send_payment_failed_notice(*, to: str, language: str = "en") -> None:
    """Tell a customer their payment failed and their Pro features are paused.

    User-facing, so four languages like every other customer email.

    The copy leads with what has NOT happened. A failed payment moves
    `subscription_status`, not `plan_tier` — standing, not entitlement — so no
    data is touched and every GET still works. Someone who reads "paused" and
    assumes their career history is gone will panic, and a support mail costs
    more than a sentence of reassurance.
    """
    lang = language if language in _PAYMENT_FAILED else "en"
    d = _PAYMENT_FAILED[lang]
    base = settings.base_url.rstrip("/")
    link = f"{base}/settings#settings-billing"
    body_html = (
        f"<p>{escape(d['line'])}</p>"
        f"<p><a href=\"{link}\">{escape(d['cta'])}</a></p>"
        f"<p>{escape(d['note'])}</p>"
    )
    text = "\n".join([d["line"], "", f"{d['cta']}: {link}", "", d["note"]])
    _send(to, d["subject"], body_html, text, what="payment-failed")


def send_backup_failure_alert(*, error: str) -> None:
    """Page the founder when the nightly database backup fails.

    The failure this exists for is not a noisy one. A cron that stops producing
    backups looks exactly like a cron that is working — the app is fine, nothing
    5xxs, and the gap is only discovered on the day a restore is needed. Render
    would also send a cron-failure notification, but that inherits a workspace
    default the API does not expose and which has never been verified, so this
    does not rely on it.

    `error` is our own BackupError text (subprocess stderr, truncated at the
    source). Escaped anyway — it can contain a Postgres error string, and this
    lands in an HTML mail client.
    """
    to = settings.founder_email
    if not to:
        log.warning("FOUNDER_EMAIL not set — backup-failure page suppressed: %s", error)
        return

    subject = "Backup FAILED — Clarumen"
    body_html = (
        "<p><strong>The nightly off-platform database backup did not "
        "complete.</strong></p>"
        f"<p><code>{escape(error)}</code></p>"
        "<p>Render point-in-time recovery still covers the last <strong>3 days</strong> "
        "(Hobby workspace), so this is not an immediate emergency — but that window is "
        "the only cover until the next successful run, and it is same-vendor.</p>"
        "<p>Interim copy, no code and no external access needed: Render dashboard "
        "&rarr; <code>clarumen-db</code> &rarr; Recovery &rarr; Create export, then "
        "<strong>download it</strong> — an export that only exists on Render is not "
        "off-platform, and Render keeps them 7 days.</p>"
        "<p>Runbook: <code>docs/20-backup-and-restore.md</code></p>"
    )
    text = "\n".join([
        "The nightly off-platform database backup did not complete.",
        "",
        f"  {error}",
        "",
        "Render PITR still covers the last 3 days (Hobby workspace), so this is not",
        "an immediate emergency - but that window is the only cover until the next",
        "successful run, and it is same-vendor.",
        "",
        "Interim copy (no code, no external access): Render dashboard -> clarumen-db",
        "-> Recovery -> Create export, then DOWNLOAD it. An export that only exists on",
        "Render is not off-platform, and Render keeps them 7 days.",
        "",
        "Runbook: docs/20-backup-and-restore.md",
    ])
    _send(to, subject, body_html, text, what="backup-failure")


def send_backup_stale_alert(*, hours: float) -> None:
    """Page the founder when no backup has succeeded for too long.

    Distinct from `send_backup_failure_alert`, and the distinction is the whole
    point. A failure alert means a run happened and broke — loud, immediate,
    already covered. This one means **no run happened at all**, which produces
    no error anywhere and is invisible to every failure-shaped detector,
    including Render's own cron-failure notification.

    Bounded to one per day by the caller's debounce.
    """
    to = settings.founder_email
    if not to:
        log.warning(
            "FOUNDER_EMAIL not set — backup staleness page suppressed (%.0fh stale)", hours
        )
        return

    days = hours / 24.0
    subject = f"No database backup for {hours:.0f}h — Clarumen"
    body_html = (
        f"<p><strong>No successful off-platform backup in {hours:.0f} hours "
        f"({days:.1f} days).</strong></p>"
        "<p>The nightly cron runs at 03:00 UTC, so this means at least two runs were "
        "missed or failed. Note that <em>nothing errored</em> — a cron that stops being "
        "invoked never fails, which is why this alert exists separately from the "
        "backup-failure one.</p>"
        "<p><strong>Check, in order:</strong></p>"
        "<ol>"
        "<li>Render dashboard &rarr; <code>clarumen-cron</code> &rarr; is it suspended, "
        "and did recent runs execute at all?</li>"
        "<li><code>/admin/health</code> &rarr; Off-platform backup &rarr; age and last error</li>"
        "<li>R2 <code>clarumen-backups/daily/</code> &rarr; is the newest object recent?</li>"
        "</ol>"
        "<p>Meanwhile Render point-in-time recovery still covers the last <strong>3 days</strong> "
        "(Hobby workspace) — same-vendor, and that window is now the only cover. "
        "For an immediate off-platform copy: Render &rarr; <code>clarumen-db</code> &rarr; "
        "Recovery &rarr; Create export, then <strong>download it</strong>.</p>"
        "<p>Runbook: <code>docs/20-backup-and-restore.md</code></p>"
    )
    text = "\n".join([
        f"No successful off-platform backup in {hours:.0f} hours ({days:.1f} days).",
        "",
        "The nightly cron runs at 03:00 UTC, so at least two runs were missed or failed.",
        "Nothing errored - a cron that stops being invoked never fails, which is why this",
        "alert exists separately from the backup-failure one.",
        "",
        "Check, in order:",
        "  1. Render -> clarumen-cron -> suspended? did recent runs execute at all?",
        "  2. /admin/health -> Off-platform backup -> age and last error",
        "  3. R2 clarumen-backups/daily/ -> is the newest object recent?",
        "",
        "Render PITR still covers the last 3 days (Hobby) - same-vendor, and now the only",
        "cover. For an immediate off-platform copy: Render -> clarumen-db -> Recovery ->",
        "Create export, then DOWNLOAD it.",
        "",
        "Runbook: docs/20-backup-and-restore.md",
    ])
    _send(to, subject, body_html, text, what="backup-stale")
