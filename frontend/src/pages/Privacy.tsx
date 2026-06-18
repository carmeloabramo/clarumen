import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { AlertCircle, ArrowLeft } from 'lucide-react'
import MarkdownView from '../components/MarkdownView'

// DRAFT skeleton content. Generic EU SaaS template covering GDPR Art. 13
// requirements (controller, processors, data categories, retention, rights,
// contact). Must be replaced with legally-reviewed copy before public launch.
// Bedrock + Stripe sections are TODO because both are pre-cloud-migration.
const DRAFT_PRIVACY_BODY = `
## Who we are

Clarumen is operated by **Wealthy Parrot** (founder: Carmelo). For any privacy question, reach us through [our contact form](/contact).

We are the *data controller* for all personal data you provide while using Clarumen.

## What data we hold

Categories of personal data we process:

- **Account data** — email address, account name, language preferences, signup date, last login time, magic-link session metadata.
- **Career data** — anything you write into Career Base (roles, achievements, positioning), Strategy Library (master CVs, LinkedIn variants), the coach (chat history, syntheses), job tracker (job ads, your notes, applications), personality test answers, mood check-ins, weekly reflections.
- **Usage data** — pseudonymous analytics events (signup, login, job-added, etc.), per-call LLM cost + token counts, error logs.

We do not collect device fingerprints, browser-history beacons, or third-party advertising cookies.

## Why we process it

- **To provide the service.** Career data feeds the LLM context that produces coaching, tailored CVs, assessments, etc. Account data authenticates you.
- **To improve the service.** Aggregated usage events guide prioritisation. Individual content is never inspected manually without your consent.
- **To comply with the law.** Audit logs of authentication events kept for breach-notification readiness (GDPR Art. 33).

We **never** sell your data. We **never** use your career content to train any model.

## Sub-processors

When you use Clarumen, your data may transit through:

| Sub-processor | Purpose | Location |
|---|---|---|
| **Anthropic** | LLM inference (Claude Opus / Sonnet / Haiku) | United States (DRAFT — migrating to AWS Bedrock eu-central-1 before public launch) |
| **Resend** | Magic-link transactional email | European Union |
| **Cloudflare** | DNS, WAF, edge cache | Global; EU egress for EU-domiciled requests |
| **Sentry** | Error tracking (PII-scrubbed before send) | DRAFT — migrating to Sentry EU before public launch |
| **TrueNAS host** | Database + object storage | European Union (operator-controlled NAS during private beta) |

A signed Data Processing Agreement (DPA) under GDPR Art. 28 is in place with each sub-processor before any EU user data reaches them.

## How long we keep it

- **Account data** — until you delete your account.
- **Career data** — until you delete it via the app (Settings → Delete account, or per-row via the relevant page).
- **Magic-link tokens** — 15 minutes (then invalidated whether used or not).
- **Authentication audit log** — 90 days, then anonymised.
- **Usage events** — 24 months for funnel + cohort analysis.

## Your rights

Under GDPR you can:

- **Access** your data (Art. 15) — full JSON export at any time via Settings → Data export.
- **Correct** your data (Art. 16) — edit any field directly in the app.
- **Delete** your data (Art. 17) — Settings → Delete account. Cascade is complete; the only retention is the anonymised audit log for breach-notification readiness.
- **Object** to processing (Art. 21) — via [our contact form](/contact).
- **Lodge a complaint** with your national supervisory authority.

## International transfers

Pre-cloud-migration (during private beta), Anthropic API calls cross to the United States under Standard Contractual Clauses. This will change before public launch: all LLM inference moves to AWS Bedrock eu-central-1 (Frankfurt) and never leaves the EU.

## Cookies

We use a single first-party session cookie (signed; carries the account session id). No analytics cookies. No marketing cookies.

## Contact

For any request related to your personal data, use [our contact form](/contact).

We respond within 30 days as required by GDPR Art. 12.

---

_Last updated: 2026-05-27. **This document is a DRAFT skeleton** intended to make Bucket A pre-UAT readiness criteria. It must be replaced with legally-reviewed copy before public launch._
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
