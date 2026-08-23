import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { AlertCircle, ArrowLeft } from 'lucide-react'
import MarkdownView from '../components/MarkdownView'

// DRAFT skeleton terms of service. Generic SaaS template; covers service
// description, account terms, acceptable use, billing-pending notice, IP,
// liability, governing law. Must be replaced with legally-reviewed copy
// before public launch.
//
// Billing sections describe a state that is now BUILT but switched off (prices
// hidden, nothing chargeable) — updated 2026-08-23 when checkout shipped. The
// self-service cancellation route is live and described accurately; Dutch
// consumer law requires cancellation in the same manner as sign-up, so that
// section must not drift back into "contact us" language. Previously: there was no Stripe
// integration (verified 2026-08-21: no dependency, no STRIPE_* env var, no
// webhook route), and /billing renders plan status only — no checkout, no
// portal, no cancel control. Anything here that reads as a live capability is a
// bug: the Cancellation section previously told users to cancel "via Settings →
// Billing", a screen that cannot stop a payment. Keep claims behind the
// integration, not ahead of it. Roadmap §1 tracks the build.
const DRAFT_TERMS_BODY = `
## What Clarumen is

Clarumen is a career-coaching software service operated by **Carmelo Abramo**. It provides a structured Career Base, an LLM-powered coach with persistent memory, tailored CV and cover-letter generation, interview preparation, personality assessments, and a job tracker.

Clarumen is **a tool, not a recruiter**. We do not place candidates, contact employers on your behalf, or guarantee job outcomes.

## Your account

You must be 16 years old or older to use Clarumen. By creating an account you confirm you meet this requirement.

You are responsible for the email address linked to your account; magic-link sign-in means anyone with access to that mailbox can sign in as you. Keep it secure.

One account per person. You may not share your account or sell access.

Clarumen is currently **invite-only**: creating a new account requires a valid invite code during the private beta.

## Acceptable use

You may not use Clarumen to:

- Generate, host, or distribute content that is illegal, defamatory, or that infringes others' rights.
- Attempt to extract, reverse-engineer, or replicate the underlying LLM prompts or system instructions.
- Probe, scan, or stress-test the service.
- Automate access beyond the stated rate limits.
- Misrepresent your identity, qualifications, or employment history in a manner that constitutes fraud against employers.

We may suspend or terminate accounts that violate these rules.

## Beta and pricing

Clarumen is currently in **private beta**. The service is free during the beta. Pricing tiers are documented at the public pricing page; charges will begin only after we explicitly notify each affected account by email at least 14 days in advance.

Checkout is **built but switched off** — prices are hidden and no card can be charged yet. When it is switched on, the published pricing applies:

- **Free / Explorer** — €0. One-time allowances, not monthly; your career base, job tracker and documents stay available and exportable regardless.
- **Pro Monthly** — €29 / month, renews monthly, cancel any time.
- **Pro · 3 months** — €69 for three months, then **€29 / month rolling**, cancellable any time. It does **not** renew as another three-month term.

Pro Annual has been **retired** and is no longer sold. Anyone still on it keeps it for their paid-through period.

We may change pricing for *future* renewals with at least 30 days' notice.

## Cancellation

**While the service is free there is nothing to cancel** — no subscription exists and no card is on file.

Once a plan is active, you can cancel it yourself at **Settings → Billing**, which opens our payment provider's portal. There you can cancel, change your card, and download invoices. Cancelling takes effect at the end of the period you have already paid for; we do not pro-rate or refund the remainder, and your access continues until then.

Changing plans works both ways. An upgrade takes effect immediately and is charged pro-rata for the rest of the period. A downgrade takes effect at the end of the current period, so you keep what you have paid for.

If a plan was arranged with you directly (by invoice or bank transfer), tell us through [our contact form](/contact) and we will end it.

You may delete your account entirely (which also cancels any active subscription) at Settings → Delete account.

## Your content

You own the content you write into Clarumen (Career Base, achievements, positioning, coach messages, etc.). You grant us a limited licence to process it for the purpose of providing the service to you.

LLM-generated outputs (tailored CVs, cover letters, interview prep, coach responses) are yours to use as you see fit. They are not warranted as factually accurate; you must review them before submitting to any employer.

## Service availability

Clarumen is provided **as is** and **as available**. During private beta there is no SLA. We aim for high uptime but make no guarantees.

If the service is unavailable, you can still export your data at any time (Settings → Data export). Your Career Base is portable JSON.

## Limitation of liability

To the maximum extent permitted by law, our total liability for any claim arising from your use of Clarumen is limited to the amount you paid us in the 12 months preceding the claim (€0 during the free beta).

We are not liable for: lost job offers, missed deadlines, hiring decisions, or any consequential damages.

## Governing law

These terms are governed by the law of **the Netherlands**, without prejudice to any mandatory consumer-protection rights you have where you live. Disputes fall to the competent courts of that jurisdiction.

## Changes to these terms

We may update these terms. Material changes will be notified by email at least 30 days in advance. Continued use after the notice period constitutes acceptance.

## Contact

Reach us through [our contact form](/contact).

---

_Last updated: 2026-06-18. **This is a working draft, not legally-reviewed copy.** It must be reviewed by a qualified lawyer before public launch._
`.trim()


export default function Terms() {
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
            {t('terms.backHome')}
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-[820px] px-6 md:px-10 py-12 md:py-16">
        <h1 className="text-[32px] md:text-[40px] font-medium tracking-display leading-[1.1] text-foreground">
          {t('terms.title')}
        </h1>
        <Alert className="mt-6 border-amber-500/40 bg-amber-50 text-amber-900 dark:bg-amber-950/40 dark:text-amber-100">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>{t('terms.draftAlertTitle')}</AlertTitle>
          <AlertDescription>{t('terms.draftAlertBody')}</AlertDescription>
        </Alert>
        <div className="mt-10">
          <MarkdownView value={DRAFT_TERMS_BODY} />
        </div>
      </main>
    </div>
  )
}
