import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { AlertCircle, ArrowLeft } from 'lucide-react'
import MarkdownView from '../components/MarkdownView'

// Working draft (not legally-reviewed). Describes the product's CURRENT
// private-beta data practices for GDPR Art. 13/14: controller, data categories,
// legal basis (Art. 6), sub-processors, transfers, retention, rights, cookies.
// The amber banner + footer flag that a qualified legal review is still required
// before public launch. Tables are intentionally avoided — MarkdownView renders
// plain react-markdown (no remark-gfm), so GFM pipe tables would not render.
const DRAFT_PRIVACY_BODY = `
## Who we are

Clarumen is operated by **Carmelo Abramo** ("we", "us"), based in Amsterdam, the Netherlands — an individual, not a company — who is the **data controller** for the personal data you provide while using Clarumen. For any privacy question, or to exercise your rights, reach us through [our contact form](/contact).

This policy describes how Clarumen handles your data today. It was drafted against the GDPR text and current guidance; a review by a qualified lawyer is still outstanding.

## What data we hold

- **Account data** — your email address, account name, language preferences, signup date, last sign-in time, and session metadata (session id, timestamps, plus the IP address and browser user-agent recorded for each sign-in).
- **Career data** — everything you write into the product: Career Base (roles, achievements, positioning), Strategy Library (master CVs, LinkedIn variants), coach conversations and syntheses, the job tracker (job ads you paste, your notes, applications), personality-test answers, mood check-ins, and weekly reflections.
- **Usage data** — pseudonymous product-analytics events (for example signup, login, job-added, and which screens or tabs you view), per-LLM-call cost and token counts, and error logs.

Some of what you choose to enter — for example mood check-ins, weekly reflections, or details in your career history — may reveal sensitive information such as health or wellbeing. You decide what to share; we process it only to provide the features you use, and you can delete it at any time.

**Mood check-ins are treated as special-category data** (GDPR Art. 9). They are switched off unless you give explicit consent, which we record with a timestamp, and you can withdraw that consent in Settings at any time — withdrawing is as easy as giving it, and both are logged so the history survives. No mood entry is recorded before you consent.

**The coach also runs an automated safety check** on messages you send it, to spot signs of distress and respond with crisis resources rather than ordinary coaching. This runs on every coach message and cannot be switched off separately, because a coach that cannot recognise a crisis is not safe to operate. We are seeking legal advice on the correct basis for this processing and will update this policy with the answer rather than leave it unstated.

We do not use device fingerprinting, cross-site tracking, or third-party advertising cookies.

## Why we process it, and our legal basis

- **To provide the service** — your career data is sent to our LLM provider to generate coaching, tailored CVs, assessments, and similar; account data signs you in. Legal basis: performance of a contract (Art. 6(1)(b)).
- **To keep the service secure** — authentication audit logs, rate-limiting, and abuse / prompt-injection detection. Legal basis: our legitimate interests (Art. 6(1)(f)).
- **To understand and improve the service** — aggregated, pseudonymous usage analytics. Legal basis: our legitimate interests (Art. 6(1)(f)).
- **To send service email** — magic-link sign-in and account notices. Legal basis: performance of a contract (Art. 6(1)(b)).

We do **not** sell your data. We do **not** use your career content to train our own models. It is sent to Amazon Bedrock only to generate your results, and under AWS's terms for Bedrock your inputs and outputs are **not used to improve the underlying models and are not shared with the model provider**. Because of how Bedrock runs models, Anthropic has no access to your prompts or the responses.

## Sub-processors

To run the service we share data with:

- **Amazon Web Services** — LLM inference through Amazon Bedrock, running Anthropic's Claude models. This is what generates coaching, CVs, and assessments. We call Bedrock's **EU inference profiles**: our endpoint region is Frankfurt, and a request may be served from any Amazon data centre within the **EU/EEA**. AWS is the processor here; Anthropic supplies the Claude models as AWS's sub-processor and has no access to your prompts or the model's responses.
- **Render** — hosting for the application and the primary database. **Frankfurt (EU)** region.
- **Cloudflare** — DNS, TLS, and edge protection; hosting for the web app; and storage for the documents we generate for you (**EU** jurisdiction).
- **Resend** — sends magic-link and account email. European Union.
- **Stripe** — payment processing and subscription management, acting as **merchant of record**: Stripe is the seller on your invoice and handles VAT. Stripe receives your email address, an internal account identifier, and any billing address you enter at checkout; card details are entered on Stripe's own payment page and never reach our systems.
- **Sentry** — error diagnostics, hosted in the **European Union**. Sensitive query parameters (including magic-link tokens) are redacted before an event is sent, and personally identifying request data is not attached.

We aim to have a data-processing agreement (GDPR Art. 28) in place with each sub-processor; DPA status for our current beta sub-processors is being confirmed before public launch.

## International transfers

Your career data is processed in the **European Union / EEA**. LLM inference runs on Amazon Bedrock's EU inference profiles — our endpoint region is Frankfurt, and an individual request may be served from another Amazon data centre inside the EU/EEA. The application and database run in Render's Frankfurt region, and the documents we generate are stored in Cloudflare's EU jurisdiction. Earlier in the private beta, inference ran against a US endpoint; that is no longer the case.

Several of these providers are US-incorporated companies operating European regions. Where a transfer outside the EU nonetheless occurs — provider support access, for example — it relies on the European Commission's Standard Contractual Clauses and, where applicable, the EU–US Data Privacy Framework.

## How long we keep it

- **Account and career data** — for as long as your account exists, then deleted when you delete it. We do not time-expire your Career Base, coach history or documents while the account is open: it is the working material the product is built on, and quietly deleting it would break the thing you came for. You can delete individual items in the app at any time, or the whole account (Settings → Delete account).
- **Accounts that go quiet** — if an account is unused for a long period we may contact you before deleting it, and will never delete it without telling you first.
- **Magic-link sign-in tokens** — 15 minutes, then they expire whether used or not.
- **Backups** — encrypted database backups are kept for at most **56 days**. When you delete your account, your data is removed from the live systems immediately, but a copy remains inside any backup taken beforehand until that backup ages out. Editing one person out of an encrypted backup is not feasible without restoring and rewriting every copy, which would create more risk than it removes, so we bound the window instead. Backups are restored only to recover from a disaster, never to bring back a deleted account.
- **Authentication audit log** — the link to your account is removed (anonymised) about 90 days after each event; de-identified rows may be kept for security analysis.
- **Pseudonymous usage analytics** — the link to your account is removed (anonymised) about 90 days after each event, and immediately when you delete your account; de-identified aggregate counts may be kept to understand product usage.

## Your rights

Under the GDPR you can:

- **Access** (Art. 15) — download a full copy of your data as JSON at any time (Settings → Data export).
- **Rectify** (Art. 16) — edit any field directly in the app.
- **Erase** (Art. 17) — delete your account (Settings → Delete account). This removes your personal data; we keep only the de-identified security and usage records described above.
- **Restrict or object** (Art. 18 and 21) — ask us to pause or stop a particular processing.
- **Portability** (Art. 20) — your JSON export is machine-readable and portable.
- **Complain** — you can lodge a complaint with your national data-protection supervisory authority (in the Netherlands, the Autoriteit Persoonsgegevens).

To exercise any right that is not self-served in the app, contact us through [our contact form](/contact). We aim to respond within one month (GDPR Art. 12).

## Automated processing

Clarumen uses automated processing to generate your results — for example job-fit assessments and match scores, CV and cover-letter tailoring, and personality and coaching insights drawn from your inputs. These outputs are **advisory only**: they support your decisions, they do not make decisions about you, and you review everything before acting on it. We do not carry out automated decision-making that produces legal or similarly significant effects within the meaning of GDPR Art. 22.

## Cookies

We set a single first-party, signed session cookie to keep you signed in. No analytics cookies, no advertising cookies, no third-party trackers.

## Changes

We may update this policy as the product and our infrastructure change. Material changes will be shown here with a new date.

## Contact

Questions or requests about your personal data: [our contact form](/contact).

---

_Last updated: 2026-08-23. **This is a working draft, not legally-reviewed copy.** It describes Clarumen's current private-beta data practices and must be reviewed by a qualified lawyer before public launch._
`.trim()


export default function Privacy() {
  const { t } = useTranslation()
  return (
    <div className="min-h-[100dvh] bg-background">
      <header className="border-b border-hairline bg-surface-1">
        <div className="mx-auto max-w-[820px] px-6 md:px-10 py-6">
          <Link
            to="/"
            className="inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground transition-colors"
          >
            <ArrowLeft className="h-4 w-4" />
            {t('privacy.backHome')}
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-[820px] px-6 md:px-10 py-12 md:py-16">
        <h1 className="text-[32px] md:text-[40px] font-medium tracking-display leading-[1.1] text-foreground">
          {t('privacy.title')}
        </h1>
        <Alert className="mt-6 border-amber-500/40 bg-amber-50 text-amber-900 dark:bg-amber-950/40 dark:text-amber-100">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>{t('privacy.draftAlertTitle')}</AlertTitle>
          <AlertDescription>{t('privacy.draftAlertBody')}</AlertDescription>
        </Alert>
        <div className="mt-10">
          <MarkdownView value={DRAFT_PRIVACY_BODY} />
        </div>
      </main>
    </div>
  )
}
