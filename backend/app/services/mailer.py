"""Transactional email — magic links and account notices.

AWS SES v2 (`sesv2`) in `settings.aws_region`. Every sender in this module
goes through `_deliver`.

Why SES and not Resend, which this replaced on 2026-09-23: Resend stores full
message *content* in the United States. Verified by retrieving a two-day-old
magic-link email through its API with the sign-in token still in the body. A
magic link is a bearer credential, so that store was an auth surface, not a
log. SES keeps no message content at rest unless an archiving configuration
set is attached — `_deliver` never attaches one, and `SES_CONFIGURATION_SET`
must never point at one that does.
"""

import logging
from html import escape

from app.config import settings
from app.demo_data import DEMO_DOMAIN

log = logging.getLogger(__name__)

# Envelope-from is env-driven (settings.mail_from) so the verified sender can
# change per environment without a code edit — read at call time, not import,
# so tests/overrides take effect.

_SES_CLIENT = None


def _ses_client():
    """Lazily built SES v2 client, cached for the process lifetime.

    Uses the dedicated SES_* credentials when set — a send-only key that can
    do nothing but `ses:SendEmail` as noreply@clarumen.com, and separately, a
    Bedrock key that cannot send mail. Unset falls back to boto3's default
    chain (local dev, or an instance role). Two worker threads racing here
    would build two clients; both work, so this is deliberately unlocked.
    """
    global _SES_CLIENT
    if _SES_CLIENT is None:
        import boto3

        creds = (
            {
                "aws_access_key_id": settings.ses_access_key_id,
                "aws_secret_access_key": settings.ses_secret_access_key,
            }
            if settings.ses_access_key_id
            else {}
        )
        _SES_CLIENT = boto3.client("sesv2", region_name=settings.aws_region, **creds)
    return _SES_CLIENT


def _provider_configured() -> bool:
    """Whether the selected provider has credentials.

    Unconfigured is the local-dev state, not an error: callers log and return
    rather than raise, which is what keeps `make dev` usable without secrets.
    Assumes static keys — a deployment using an instance role instead would
    need this loosened for the SES branch.
    """
    return bool(settings.ses_access_key_id or settings.aws_access_key_id)


def _deliver(to: str, subject: str, html: str, text: str, *, what: str) -> None:
    """Send one email through SES. Raises on provider error; callers decide
    whether mail is best-effort."""
    # Demo mode: sample accounts live on a `.invalid` domain. Nothing is ever
    # sent there — not even an attempt, which SES would count as a bounce.
    if to.strip().lower().endswith("@" + DEMO_DOMAIN):
        log.info("mail to a demo address suppressed (%s)", what)
        return
    extra = (
        {"ConfigurationSetName": settings.ses_configuration_set}
        if settings.ses_configuration_set
        else {}
    )
    resp = _ses_client().send_email(
        FromEmailAddress=settings.mail_from,
        Destination={"ToAddresses": [to]},
        Content={
            "Simple": {
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Html": {"Data": html, "Charset": "UTF-8"},
                    "Text": {"Data": text, "Charset": "UTF-8"},
                },
            }
        },
        **extra,
    )
    # Provider id and kind only. No recipient, no body: the point of the move
    # is that no system keeps a readable copy of these messages.
    log.info("mail.sent provider=ses what=%s message_id=%s", what, resp.get("MessageId"))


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

    if not _provider_configured():
        log.warning("SES credentials not set — magic link would be: %s", link)
        return

    _deliver(email, subject, html, text, what="magic-link")


# (subject, body) for the reply to a sign-up attempt without a usable invite
# code. /auth/request answers every address the same way (so it can't be used
# to learn which emails have accounts); the reason a sign-up didn't go through
# arrives here, in the mailbox of the person who asked.
_INVITE_REQUIRED: dict[str, tuple[str, str]] = {
    "en": (
        "Your Clarumen sign-up",
        "Someone — hopefully you — tried to create a Clarumen account with this address. "
        "Sign-ups are invite-only right now, and no valid invite code came with the request "
        "(it was missing, already used, or expired). If you have a code, go back to "
        "{url}/signup and enter it with your email. If you didn't try to sign up, ignore "
        "this email.",
    ),
    "it": (
        "La tua iscrizione a Clarumen",
        "Qualcuno — speriamo tu — ha provato a creare un account Clarumen con questo "
        "indirizzo. Al momento ci si iscrive solo su invito, e la richiesta non conteneva "
        "un codice valido (mancava, era già stato usato o era scaduto). Se hai un codice, "
        "torna su {url}/signup e inseriscilo insieme alla tua email. Se non hai provato a "
        "iscriverti, ignora questa email.",
    ),
    "es": (
        "Tu registro en Clarumen",
        "Alguien — esperamos que tú — intentó crear una cuenta de Clarumen con esta "
        "dirección. Por ahora el registro es solo por invitación, y la solicitud no "
        "incluía un código válido (faltaba, ya se había usado o había caducado). Si tienes "
        "un código, vuelve a {url}/signup e introdúcelo junto con tu correo. Si no "
        "intentaste registrarte, ignora este correo.",
    ),
    "fr": (
        "Votre inscription à Clarumen",
        "Quelqu'un — vous, espérons-le — a essayé de créer un compte Clarumen avec cette "
        "adresse. Les inscriptions se font uniquement sur invitation pour le moment, et la "
        "demande ne contenait pas de code valide (absent, déjà utilisé ou expiré). Si vous "
        "avez un code, retournez sur {url}/signup et saisissez-le avec votre e-mail. Si "
        "vous n'avez pas essayé de vous inscrire, ignorez cet e-mail.",
    ),
}


def send_invite_required(email: str, base_url: str, language: str = "en") -> None:
    """Tell a would-be new user why no sign-in link came: no valid invite."""
    lang = language if language in _INVITE_REQUIRED else "en"
    subject, body = _INVITE_REQUIRED[lang]
    body = body.format(url=base_url)
    _send(email, subject, f"<p>{escape(body)}</p>", body, what="invite-required")


# (subject, body) for the reply to a sign-up attempt once the beta signup cap
# (platform_config.signup_cap, migration 0209) is reached. Same reasoning as
# _INVITE_REQUIRED: the API answers every address alike, the reason goes here.
_SIGNUPS_CLOSED: dict[str, tuple[str, str]] = {
    "en": (
        "Your Clarumen sign-up",
        "Someone — hopefully you — tried to create a Clarumen account with this address. "
        "The beta is full right now, so no new accounts can be created, even with an invite "
        "code (your code has not been used). We'll let people in again as places open up. "
        "If you didn't try to sign up, ignore this email.",
    ),
    "it": (
        "La tua iscrizione a Clarumen",
        "Qualcuno — speriamo tu — ha provato a creare un account Clarumen con questo "
        "indirizzo. Al momento la beta è al completo, quindi non è possibile creare nuovi "
        "account, nemmeno con un codice di invito (il tuo codice non è stato usato). "
        "Riapriremo le iscrizioni quando si libereranno posti. Se non hai provato a "
        "iscriverti, ignora questa email.",
    ),
    "es": (
        "Tu registro en Clarumen",
        "Alguien — esperamos que tú — intentó crear una cuenta de Clarumen con esta "
        "dirección. Ahora mismo la beta está completa, así que no se pueden crear cuentas "
        "nuevas, ni siquiera con un código de invitación (tu código no se ha usado). "
        "Volveremos a abrir el registro cuando haya plazas. Si no intentaste registrarte, "
        "ignora este correo.",
    ),
    "fr": (
        "Votre inscription à Clarumen",
        "Quelqu'un — vous, espérons-le — a essayé de créer un compte Clarumen avec cette "
        "adresse. La bêta est complète pour le moment : aucun nouveau compte ne peut être "
        "créé, même avec un code d'invitation (votre code n'a pas été utilisé). Nous "
        "rouvrirons les inscriptions dès que des places se libéreront. Si vous n'avez pas "
        "essayé de vous inscrire, ignorez cet e-mail.",
    ),
}


def send_signups_closed(email: str, language: str = "en") -> None:
    """Tell a would-be new user why no sign-in link came: the beta is full."""
    lang = language if language in _SIGNUPS_CLOSED else "en"
    subject, body = _SIGNUPS_CLOSED[lang]
    _send(email, subject, f"<p>{escape(body)}</p>", body, what="signups-closed")


def _send(to: str, subject: str, html: str, text: str, *, what: str) -> None:
    """Shared transactional send used by every notice below. Kept as the seam
    the tests monkeypatch — provider selection lives in `_deliver`."""
    if not _provider_configured():
        log.warning("SES credentials not set — %s email to %s suppressed", what, to)
        return
    _deliver(to, subject, html, text, what=what)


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
    # The User-Agent is attacker-controlled (any client can send any header),
    # so it is HTML-escaped before it reaches the email body.
    device_str = (device or "unknown")[:120]
    html = (
        f"<p>{intro}</p>"
        f"<p><strong>{device_label}:</strong> {escape(device_str)}<br>"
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
    # new_email is typed by whoever holds the session; escape it for the HTML part.
    _send(old_email, subject, f"<p>{escape(body)}</p>", body, what="email-change-notice")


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


def send_ops_digest(*, subject: str, html: str, text: str) -> None:
    """The nightly ops digest to the founder (services/ops_digest.py builds it;
    every value in `html` is escaped there)."""
    to = settings.founder_email
    if not to:
        log.warning("FOUNDER_EMAIL not set — ops digest suppressed")
        return
    _send(to, subject, html, text, what="ops-digest")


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


# Art. 8(7) CRD confirmation of the concluded contract, on a durable medium.
#
# Why an email and not the Terms page: CJEU *Content Services* (C-49/11) held
# that information behind a website hyperlink is NOT "provided on a durable
# medium" — a page the trader can silently edit fails the test, which requires
# the consumer to possess, store and reproduce the information unchanged. So the
# rewritten Terms satisfy Art. 6(1) at the point of sale but do NOT satisfy
# Art. 8(7); only something delivered to the consumer does.
#
# Art. 8(7)(b) (confirming the Art. 16(m) waiver) is deliberately absent: that
# waiver is unavailable to us — a personalised subscription is a digital SERVICE
# per CJEU C-234/25 — so there is no waiver to confirm. What IS confirmed is the
# Art. 8(8) express request, which is what converts a withdrawal from a full
# refund into a proportionate one.
#
# ⚠ Incomplete until the trader's geographical address exists (Art. 6(1)(b)).
# See docs/27-business-setup.md — the KVK registration supplies it.
_PURCHASE_CONFIRMATION: dict[str, dict[str, str]] = {
    "en": {
        "subject": "Your Clarumen subscription — confirmation and your right to withdraw",
        "intro": (
            "Thanks for subscribing to Clarumen. This email confirms your "
            "contract; keep it."
        ),
        "planLabel": "Plan",
        "withdrawTitle": "Your right to withdraw, within 14 days",
        "withdrawBody": (
            "You may withdraw from this contract within 14 days of subscribing, without "
            "giving any reason. Tell us through the contact form and we will refund you "
            "within 14 days, using the same payment method."
        ),
        "proRata": (
            "You asked us to start immediately at checkout. Because of that, if you "
            "withdraw you pay a proportionate amount for the time you actually had "
            "access, and we refund the rest."
        ),
        "cancelTitle": "Cancelling is different",
        "cancelBody": (
            "Cancelling stops the next renewal and you keep access until the period you "
            "have paid for ends. Withdrawing ends the contract now. You can cancel any "
            "time at Settings > Billing."
        ),
        "formTitle": "Model withdrawal form",
        "formIntro": (
            "Complete and return this form only if you wish to withdraw from the contract."
        ),
    },
    "it": {
        "subject": "Il tuo abbonamento Clarumen — conferma e diritto di recesso",
        "intro": (
            "Grazie per esserti abbonato a Clarumen. Questa email conferma il "
            "contratto: conservala."
        ),
        "planLabel": "Piano",
        "withdrawTitle": "Il tuo diritto di recesso, entro 14 giorni",
        "withdrawBody": (
            "Puoi recedere da questo contratto entro 14 giorni dall'attivazione, senza "
            "doverne indicare il motivo. Comunicacelo tramite il modulo di contatto e ti "
            "rimborseremo entro 14 giorni, con lo stesso metodo di pagamento."
        ),
        "proRata": (
            "Al momento dell'acquisto hai chiesto di iniziare subito. Per questo, se "
            "recederai, pagherai un importo proporzionale al periodo in cui hai avuto "
            "accesso e ti rimborseremo il resto."
        ),
        "cancelTitle": "La disdetta e' un'altra cosa",
        "cancelBody": (
            "La disdetta interrompe il rinnovo successivo e mantieni l'accesso fino alla "
            "fine del periodo gia' pagato. Il recesso chiude subito il contratto. Puoi "
            "disdire quando vuoi da Impostazioni > Fatturazione."
        ),
        "formTitle": "Modulo di recesso tipo",
        "formIntro": (
            "Compila e restituisci questo modulo solo se desideri recedere dal contratto."
        ),
    },
    "es": {
        "subject": "Tu suscripcion a Clarumen — confirmacion y derecho de desistimiento",
        "intro": (
            "Gracias por suscribirte a Clarumen. Este correo confirma tu "
            "contrato: consérvalo."
        ),
        "planLabel": "Plan",
        "withdrawTitle": "Tu derecho de desistimiento, en 14 dias",
        "withdrawBody": (
            "Puedes desistir de este contrato en un plazo de 14 dias desde la suscripcion, "
            "sin necesidad de justificacion. Comunicanoslo a traves del formulario de "
            "contacto y te reembolsaremos en 14 dias, con el mismo metodo de pago."
        ),
        "proRata": (
            "Al contratar pediste que empezaramos de inmediato. Por eso, si desistes, "
            "pagaras un importe proporcional al tiempo que hayas tenido acceso y te "
            "reembolsaremos el resto."
        ),
        "cancelTitle": "Cancelar es distinto",
        "cancelBody": (
            "Cancelar detiene la siguiente renovacion y conservas el acceso hasta que "
            "termine el periodo ya pagado. Desistir finaliza el contrato de inmediato. "
            "Puedes cancelar cuando quieras en Ajustes > Facturacion."
        ),
        "formTitle": "Formulario de desistimiento modelo",
        "formIntro": (
            "Complete y envie este formulario solo si desea desistir del contrato."
        ),
    },
    "fr": {
        "subject": "Votre abonnement Clarumen — confirmation et droit de retractation",
        "intro": (
            "Merci de votre abonnement a Clarumen. Cet e-mail confirme votre "
            "contrat : conservez-le."
        ),
        "planLabel": "Formule",
        "withdrawTitle": "Votre droit de retractation, sous 14 jours",
        "withdrawBody": (
            "Vous pouvez vous retracter de ce contrat dans les 14 jours suivant "
            "l'abonnement, sans avoir a vous justifier. Informez-nous via le formulaire "
            "de contact et nous vous rembourserons sous 14 jours, par le meme moyen de "
            "paiement."
        ),
        "proRata": (
            "Vous avez demande a la commande que nous commencions immediatement. De ce "
            "fait, si vous vous retractez, vous paierez un montant proportionnel a la "
            "duree pendant laquelle vous avez eu acces, et nous vous rembourserons le reste."
        ),
        "cancelTitle": "La resiliation est autre chose",
        "cancelBody": (
            "La resiliation arrete le renouvellement suivant et vous conservez l'acces "
            "jusqu'a la fin de la periode deja payee. La retractation met fin au contrat "
            "immediatement. Vous pouvez resilier a tout moment dans Parametres > Facturation."
        ),
        "formTitle": "Formulaire de retractation type",
        "formIntro": (
            "Ne completez et ne renvoyez ce formulaire que si vous souhaitez "
            "vous retracter."
        ),
    },
}

#: Plan names as they appear to the buyer. Deliberately not derived from the
#: price nickname: this goes in a contract confirmation, so it must match the
#: published pricing copy rather than whatever a Stripe object is called.
_PLAN_LABELS = {
    "pro_monthly": "Clarumen Pro — monthly",
    "pro_quarterly": "Clarumen Pro — 3-month pass",
    "pro_annual": "Clarumen Pro — annual (retired)",
}


def send_purchase_confirmation(*, to: str, plan: str, language: str = "en") -> None:
    """Confirm a concluded subscription contract on a durable medium (Art. 8(7)).

    Best-effort like `send_payment_failed_notice`: the caller must not let a mail
    failure roll back the entitlement, because Stripe would then retry an event
    that was applied correctly. But note what a silent failure costs here — the
    Art. 6(1) information would never reach the consumer on a durable medium,
    which is one of the two conditions in Art. 14(4)(a) that turn a withdrawal
    into a FULL refund rather than a proportionate one. So the caller logs it at
    a level someone will see.
    """
    lang = language if language in _PURCHASE_CONFIRMATION else "en"
    d = _PURCHASE_CONFIRMATION[lang]
    base = settings.base_url.rstrip("/")
    contact = f"{base}/contact"
    plan_label = _PLAN_LABELS.get(plan, plan)

    # Annex I(B) model form. Field order and wording follow the Annex rather than
    # being paraphrased — a form that reads better but omits a required field is
    # not the model form.
    form_lines = [
        d["formIntro"],
        "",
        "To Carmelo Abramo (Clarumen), via " + contact + ":",
        "",
        "I/We hereby give notice that I/We withdraw from my/our contract for the "
        "provision of the following service: " + plan_label,
        "",
        "Ordered on: ______________________",
        "Name of consumer(s): ______________________",
        "Address of consumer(s): ______________________",
        "Signature of consumer(s) (only if this form is notified on paper): ______",
        "Date: ______________________",
    ]

    body_html = (
        f"<p>{escape(d['intro'])}</p>"
        f"<p><strong>{escape(d['planLabel'])}:</strong> {escape(plan_label)}</p>"
        f"<h3>{escape(d['withdrawTitle'])}</h3>"
        f"<p>{escape(d['withdrawBody'])}</p>"
        f"<p>{escape(d['proRata'])}</p>"
        f"<h3>{escape(d['cancelTitle'])}</h3>"
        f"<p>{escape(d['cancelBody'])}</p>"
        f"<h3>{escape(d['formTitle'])}</h3>"
        "<pre>" + escape("\n".join(form_lines)) + "</pre>"
    )
    text = "\n".join(
        [
            d["intro"],
            "",
            f"{d['planLabel']}: {plan_label}",
            "",
            d["withdrawTitle"],
            d["withdrawBody"],
            d["proRata"],
            "",
            d["cancelTitle"],
            d["cancelBody"],
            "",
            d["formTitle"],
            *form_lines,
        ]
    )
    _send(to, d["subject"], body_html, text, what="purchase-confirmation")


# Acknowledgement of receipt for anything submitted through the contact form.
#
# Required, not courtesy. Annex I(A) instruction 3 of the CRD: where a trader
# offers electronic submission of a withdrawal on its website — which we do, both
# Terms and Privacy point at /contact — the withdrawal instructions must promise
# "an acknowledgement of receipt of such a withdrawal on a durable medium (e.g.
# by e-mail) without delay". Until 2026-08-26 the contact form mailed the founder
# and sent the submitter nothing at all.
#
# Deliberately sent for EVERY contact submission rather than only ones labelled
# as a withdrawal. A withdrawal needs no particular form of words — "any other
# unequivocal statement" counts — so asking the user to self-classify would make
# our compliance depend on their phrasing. Acknowledging everything is both
# simpler and strictly safer, and it serves the Art. 12 DSAR clock too, since
# data-subject requests arrive through the same form.
#
# The timestamp matters: for a withdrawal the consumer meets the deadline by
# SENDING before it expires, while our 14-day refund clock runs from receipt.
# Stating the received date pins both.
_CONTACT_ACK: dict[str, dict[str, str]] = {
    "en": {
        "subject": "We received your message — Clarumen",
        "line": "Thanks for writing. We have your message and will reply as soon as we can.",
        "withdrawal": (
            "If your message was a withdrawal from your subscription, or a request "
            "about your personal data, treat this email as your acknowledgement of "
            "receipt. We received it on the date this email was sent."
        ),
        "note": "You do not need to do anything else.",
    },
    "it": {
        "subject": "Abbiamo ricevuto il tuo messaggio — Clarumen",
        "line": (
            "Grazie per averci scritto. Abbiamo il tuo messaggio e ti risponderemo "
            "il prima possibile."
        ),
        "withdrawal": (
            "Se il tuo messaggio era un recesso dall'abbonamento, o una richiesta "
            "relativa ai tuoi dati personali, considera questa email come conferma "
            "di ricezione. L'abbiamo ricevuto nella data di invio di questa email."
        ),
        "note": "Non devi fare altro.",
    },
    "es": {
        "subject": "Hemos recibido tu mensaje — Clarumen",
        "line": (
            "Gracias por escribirnos. Tenemos tu mensaje y te responderemos lo "
            "antes posible."
        ),
        "withdrawal": (
            "Si tu mensaje era un desistimiento de tu suscripcion, o una solicitud "
            "sobre tus datos personales, considera este correo como tu acuse de "
            "recibo. Lo recibimos en la fecha de envio de este correo."
        ),
        "note": "No necesitas hacer nada mas.",
    },
    "fr": {
        "subject": "Nous avons bien recu votre message — Clarumen",
        "line": (
            "Merci de nous avoir ecrit. Nous avons votre message et vous repondrons "
            "des que possible."
        ),
        "withdrawal": (
            "Si votre message etait une retractation de votre abonnement, ou une "
            "demande concernant vos donnees personnelles, considerez cet e-mail "
            "comme votre accuse de reception. Nous l'avons recu a la date d'envoi "
            "de cet e-mail."
        ),
        "note": "Vous n'avez rien d'autre a faire.",
    },
}


def send_contact_acknowledgement(*, to: str, language: str = "en") -> None:
    """Acknowledge receipt of a contact-form submission, on a durable medium.

    Best-effort like the other transactional senders — the lead row is the source
    of truth and a mail outage must not fail the submission. But the caller logs
    a failure at ERROR rather than swallowing it: a missed acknowledgement is a
    compliance gap under Annex I(A) instruction 3, not a cosmetic one.
    """
    lang = language if language in _CONTACT_ACK else "en"
    d = _CONTACT_ACK[lang]
    body_html = (
        f"<p>{escape(d['line'])}</p>"
        f"<p>{escape(d['withdrawal'])}</p>"
        f"<p>{escape(d['note'])}</p>"
    )
    text = "\n\n".join([d["line"], d["withdrawal"], d["note"]])
    _send(to, d["subject"], body_html, text, what="contact-ack")


# Receipt for a withdrawal submitted through the function art. 6:230oa BW
# requires us to provide.
#
# Distinct from `send_contact_acknowledgement`, which covers anything arriving
# through the contact form. This one answers a stricter provision: art. 6:230oa(4)
# requires confirmation "onverwijld op een duurzame gegevensdrager, onder
# vermelding van informatie over de inhoud van de verklaring en de datum en het
# tijdstip van indiening" — so it must restate WHAT was declared and WHEN, not
# merely acknowledge that something arrived.
_WITHDRAWAL_RECEIPT: dict[str, dict[str, str]] = {
    "en": {
        "subject": "Your withdrawal has been received — Clarumen",
        "intro": (
            "We have received your withdrawal from your Clarumen subscription. "
            "This email is your confirmation of receipt. Keep it."
        ),
        "declared": "What you declared",
        "nameLabel": "Name",
        "contractLabel": "Contract withdrawn from",
        "submittedLabel": "Submitted",
        "next": (
            "Your subscription has been cancelled. We will refund you within 14 "
            "days, using the same payment method you paid with. If you asked us to "
            "start immediately, you pay a proportionate amount for the time you had "
            "access and we refund the rest."
        ),
        "stopUse": "Please stop using the paid features from now on.",
    },
    "it": {
        "subject": "Abbiamo ricevuto il tuo recesso — Clarumen",
        "intro": (
            "Abbiamo ricevuto il tuo recesso dall'abbonamento Clarumen. Questa "
            "email è la tua conferma di ricezione: conservala."
        ),
        "declared": "Cosa hai dichiarato",
        "nameLabel": "Nome",
        "contractLabel": "Contratto oggetto di recesso",
        "submittedLabel": "Inviato il",
        "next": (
            "Il tuo abbonamento è stato disdetto. Ti rimborseremo entro 14 giorni "
            "con lo stesso metodo di pagamento. Se ci avevi chiesto di iniziare "
            "subito, pagherai un importo proporzionale al periodo in cui hai avuto "
            "accesso e ti rimborseremo il resto."
        ),
        "stopUse": "Ti chiediamo di non utilizzare più le funzioni a pagamento.",
    },
    "es": {
        "subject": "Hemos recibido tu desistimiento — Clarumen",
        "intro": (
            "Hemos recibido tu desistimiento de la suscripcion a Clarumen. Este "
            "correo es tu confirmacion de recepcion: consérvalo."
        ),
        "declared": "Lo que has declarado",
        "nameLabel": "Nombre",
        "contractLabel": "Contrato del que desistes",
        "submittedLabel": "Enviado el",
        "next": (
            "Tu suscripcion ha sido cancelada. Te reembolsaremos en un plazo de 14 "
            "dias con el mismo metodo de pago. Si nos pediste empezar de inmediato, "
            "pagaras un importe proporcional al tiempo que tuviste acceso y te "
            "reembolsaremos el resto."
        ),
        "stopUse": "Te pedimos que dejes de usar las funciones de pago.",
    },
    "fr": {
        "subject": "Votre retractation a bien ete recue — Clarumen",
        "intro": (
            "Nous avons recu votre retractation de votre abonnement Clarumen. Cet "
            "e-mail constitue votre accuse de reception : conservez-le."
        ),
        "declared": "Ce que vous avez declare",
        "nameLabel": "Nom",
        "contractLabel": "Contrat concerne",
        "submittedLabel": "Envoye le",
        "next": (
            "Votre abonnement a ete resilie. Nous vous rembourserons sous 14 jours "
            "par le meme moyen de paiement. Si vous nous aviez demande de commencer "
            "immediatement, vous paierez un montant proportionnel a la duree "
            "pendant laquelle vous avez eu acces et nous vous rembourserons le reste."
        ),
        "stopUse": "Nous vous demandons de ne plus utiliser les fonctions payantes.",
    },
}


def send_withdrawal_receipt(
    *,
    to: str,
    consumer_name: str,
    contract: str,
    submitted_at: str,
    language: str = "en",
) -> None:
    """Confirm receipt of a withdrawal, restating its content and timestamp.

    `submitted_at` is passed in rather than generated here: art. 6:230oa(4) wants
    the time of *submission*, and the value the consumer is told must be the value
    persisted on the `withdrawal_requests` row. Formatting it at send time from a
    fresh clock would quietly produce a different one.
    """
    lang = language if language in _WITHDRAWAL_RECEIPT else "en"
    d = _WITHDRAWAL_RECEIPT[lang]
    rows = [
        (d["nameLabel"], consumer_name),
        (d["contractLabel"], contract),
        (d["submittedLabel"], submitted_at),
    ]
    body_html = (
        f"<p>{escape(d['intro'])}</p>"
        f"<h3>{escape(d['declared'])}</h3>"
        "<ul>"
        + "".join(f"<li><strong>{escape(k)}:</strong> {escape(v)}</li>" for k, v in rows)
        + "</ul>"
        f"<p>{escape(d['next'])}</p>"
        f"<p>{escape(d['stopUse'])}</p>"
    )
    text = "\n".join(
        [d["intro"], "", d["declared"]]
        + [f"{k}: {v}" for k, v in rows]
        + ["", d["next"], "", d["stopUse"]]
    )
    _send(to, d["subject"], body_html, text, what="withdrawal-receipt")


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


def send_classifier_fail_open_alert(*, classifier: str, count: int, window_minutes: int) -> None:
    """Page the founder when a guardrail classifier keeps failing open.

    The distress and topic classifiers fail OPEN on any error, so an outage
    looks like a quiet day. Explicit self-harm wording is still caught by the
    keyword backstop (services/distress_keywords.py); subtle distress and the
    off-topic guard are not.
    """
    to = settings.founder_email
    if not to:
        log.warning(
            "FOUNDER_EMAIL not set — classifier fail-open page suppressed: %s x%d",
            classifier, count,
        )
        return
    name = escape(classifier)
    subject = f"Guardrail degraded: {classifier} failing open — Clarumen"
    body_html = (
        f"<p><strong>{name} failed open {count} times in the last "
        f"{window_minutes} minutes.</strong></p>"
        "<p>While this lasts, coach turns pass that check unclassified. Explicit "
        "self-harm wording is still caught by the keyword backstop; subtle distress "
        "and off-topic messages are not.</p>"
        "<p>Check the provider status and the api logs; the counters are on "
        "Admin &rarr; Health. You get at most one of these per hour per check.</p>"
    )
    text = "\n".join([
        f"{classifier} failed open {count} times in the last {window_minutes} minutes.",
        "",
        "While this lasts, coach turns pass that check unclassified. Explicit",
        "self-harm wording is still caught by the keyword backstop; subtle distress",
        "and off-topic messages are not.",
        "",
        "Check the provider status and the api logs; counters are on Admin -> Health.",
        "At most one of these per hour per check.",
    ])
    _send(to, subject, body_html, text, what="classifier-fail-open")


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


# ── coach invitation ─────────────────────────────────────────────────────────
# (subject, intro, what-it-is, control, cta, note-label, ignore)
# `{coach}` is the coach's display name. Sent in the COACH's interface language
# — the invitee may have no account, so theirs is unknown.
_PRACTICE_INVITE: dict[str, tuple[str, str, str, str, str, str, str]] = {
    "en": (
        "{coach} invited you to Clarumen",
        "{coach} is your career coach and would like to work with you on Clarumen.",
        "Clarumen helps you build a clear picture of your career — what you have done, "
        "where you want to go, and how to present it — before and between your sessions.",
        "You stay in control: after you sign in you choose what {coach} can see, and you "
        "can stop sharing at any time. Your conversations with Clarumen's AI coach are "
        "never shared.",
        "Open the invitation",
        "A note from {coach}:",
        "Sign in or create your account with this email address. If you weren't expecting "
        "this, you can ignore it — nothing is shared unless you accept.",
    ),
    "it": (
        "{coach} ti ha invitato su Clarumen",
        "{coach} è il tuo career coach e vorrebbe lavorare con te su Clarumen.",
        "Clarumen ti aiuta a costruire un quadro chiaro della tua carriera — cosa hai fatto, "
        "dove vuoi andare e come presentarlo — prima e tra una sessione e l'altra.",
        "Il controllo resta tuo: dopo l'accesso scegli cosa {coach} può vedere e puoi "
        "interrompere la condivisione in qualsiasi momento. Le tue conversazioni con il "
        "coach AI di Clarumen non vengono mai condivise.",
        "Apri l'invito",
        "Un messaggio da {coach}:",
        "Accedi o crea il tuo account con questo indirizzo email. Se non ti aspettavi questo "
        "invito puoi ignorarlo — nulla viene condiviso se non accetti.",
    ),
    "es": (
        "{coach} te ha invitado a Clarumen",
        "{coach} es tu coach de carrera y quiere trabajar contigo en Clarumen.",
        "Clarumen te ayuda a construir una imagen clara de tu carrera — lo que has hecho, "
        "adónde quieres ir y cómo presentarlo — antes de tus sesiones y entre ellas.",
        "Tú mantienes el control: al iniciar sesión eliges qué puede ver {coach} y puedes "
        "dejar de compartir en cualquier momento. Tus conversaciones con el coach de IA "
        "de Clarumen nunca se comparten.",
        "Abrir la invitación",
        "Una nota de {coach}:",
        "Inicia sesión o crea tu cuenta con esta dirección de correo. Si no esperabas esta "
        "invitación puedes ignorarla — no se comparte nada si no aceptas.",
    ),
    "fr": (
        "{coach} vous a invité sur Clarumen",
        "{coach} est votre coach de carrière et souhaite travailler avec vous sur Clarumen.",
        "Clarumen vous aide à construire une vision claire de votre carrière — ce que vous "
        "avez accompli, où vous voulez aller et comment le présenter — avant et entre vos "
        "séances.",
        "Vous gardez le contrôle : après connexion, vous choisissez ce que {coach} peut voir "
        "et vous pouvez arrêter le partage à tout moment. Vos conversations avec le coach IA "
        "de Clarumen ne sont jamais partagées.",
        "Ouvrir l'invitation",
        "Un mot de {coach} :",
        "Connectez-vous ou créez votre compte avec cette adresse e-mail. Si vous n'attendiez "
        "pas cette invitation, vous pouvez l'ignorer — rien n'est partagé sans votre accord.",
    ),
}


def send_practice_invite(
    *, to: str, coach_name: str, note: str | None, base_url: str, language: str = "en"
) -> None:
    """Invitation from a human coach to a client (services/practice.invite).

    `coach_name` and `note` are written by the coach and land in someone
    else's inbox, so both are HTML-escaped; the note is additionally shown as
    a quoted block, never interpolated into our own sentences. The link
    carries no token — the invitation is matched by email after sign-in.
    """
    lang = language if language in _PRACTICE_INVITE else "en"
    subject_t, intro_t, what, control_t, cta, note_label_t, ignore = _PRACTICE_INVITE[lang]
    # Newlines in a display name would let it break out of the Subject header.
    name = " ".join((coach_name or "").split())[:120] or "Your coach"
    link = f"{base_url}/coach-invite"
    e_name = escape(name)

    subject = subject_t.format(coach=name)
    note_html = ""
    note_text = ""
    if note:
        note_html = (
            f"<p>{escape(note_label_t.format(coach=name))}</p>"
            f"<blockquote>{escape(note)}</blockquote>"
        )
        note_text = f"\n\n{note_label_t.format(coach=name)}\n> " + note.replace("\n", "\n> ")
    html = (
        f"<p>{intro_t.format(coach=e_name)}</p>"
        f"<p>{what}</p>"
        f"{note_html}"
        f"<p>{control_t.format(coach=e_name)}</p>"
        f'<p><a href="{link}">{cta}</a></p>'
        f"<p>{ignore}</p>"
    )
    text = (
        f"{intro_t.format(coach=name)}\n\n{what}{note_text}\n\n"
        f"{control_t.format(coach=name)}\n\n{cta}: {link}\n\n{ignore}"
    )
    _send(to, subject, html, text, what="practice-invite")
