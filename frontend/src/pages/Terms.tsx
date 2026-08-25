import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { AlertCircle, ArrowLeft } from 'lucide-react'
import MarkdownView from '../components/MarkdownView'

// DRAFT skeleton terms of service. Generic SaaS template; covers service
// description, account terms, acceptable use, billing, IP, liability, and
// governing law. Must be replaced with legally-reviewed copy before public
// launch.
//
// ⚠ THIS COPY IS WRITTEN FOR THE LAUNCHED STATE AND CURRENTLY RUNS AHEAD OF IT.
// Rewritten 2026-08-25 for the paid public launch: it describes live plans,
// Stripe as merchant of record, and a right of withdrawal from an actual
// contract. None of that is true while `SHOW_PRICES` is false and the Stripe
// key is a sandbox one.
//
// So this file MUST ship in the same release as: SHOW_PRICES=true, live Stripe
// keys on clarumen-api, and Managed Payments enabled for live mode. Shipping it
// earlier breaks rule 2 below in the opposite direction to the usual — copy
// promising a contract nobody can enter. Shipping the flag without this file
// leaves buyers with no withdrawal information at all, which under
// Art. 14(4)(a) means every withdrawal inside 14 days is refunded in full.
// Either half alone is worse than neither.
//
// Two rules this file has already broken once each:
//   1. Cancellation must describe the real self-service route. Dutch consumer
//      law (Wet van Dam) requires cancellation in the same manner as sign-up,
//      so this section must not drift back into "contact us" language.
//   2. Nothing here may describe a capability that is not live. It once told
//      users to cancel "via Settings -> Billing" months before that screen
//      could stop a payment.
//
//   3. (added 2026-08-25) The right-of-withdrawal section is not boilerplate and
//      must not be trimmed to look tidier. CJEU Sky Österreich (C-234/25) makes
//      this a digital SERVICE, so the Art. 16(m) waiver is unavailable and the
//      right survives every purchase. Reasoning and sources: docs/24.
//
// Still open: the Art. 6(1)(b) geographical address. "Amsterdam, the
// Netherlands" is a city, not the address the CRD requires, and the model
// withdrawal form points at the contact form as a stand-in.
const DRAFT_TERMS_BODY = `
## What Clarumen is

Clarumen is a career-coaching software service operated by **Carmelo Abramo**. It provides a structured Career Base, an LLM-powered coach with persistent memory, tailored CV and cover-letter generation, interview preparation, personality assessments, and a job tracker.

Clarumen is **a tool, not a recruiter**. We do not place candidates, contact employers on your behalf, or guarantee job outcomes.

## Your account

You must be 16 years old or older to use Clarumen. By creating an account you confirm you meet this requirement.

You are responsible for the email address linked to your account; magic-link sign-in means anyone with access to that mailbox can sign in as you. Keep it secure.

One account per person. You may not share your account or sell access.

One account per person is enforced by email address.

## Acceptable use

You may not use Clarumen to:

- Generate, host, or distribute content that is illegal, defamatory, or that infringes others' rights.
- Attempt to extract, reverse-engineer, or replicate the underlying LLM prompts or system instructions.
- Probe, scan, or stress-test the service.
- Automate access beyond the stated rate limits.
- Misrepresent your identity, qualifications, or employment history in a manner that constitutes fraud against employers.

We may suspend or terminate accounts that violate these rules.

## Plans and pricing

All prices include VAT. Payments are handled by Stripe, which acts as merchant of record and appears as the seller on your invoice.

- **Free / Explorer** — €0. One-time allowances, not monthly; your Career Base, job tracker and documents stay available and exportable regardless.
- **Pro Monthly** — €29 / month, renews monthly, cancel any time.
- **Pro · 3 months** — €69 for three months, then **€29 / month rolling**, cancellable any time. It does **not** renew as another three-month term.

Pro Annual has been **retired** and is no longer sold. Anyone still on it keeps it for their paid-through period.

We may change pricing for *future* renewals with at least 30 days' notice. We will never start charging an account that is currently on the free plan without at least **14 days' notice by email** first.

## Right of withdrawal

If you are a consumer in the EU, you have **14 days** from the day you subscribe to withdraw from the contract, **without giving any reason**.

**How to withdraw.** Send us a clear statement through [our contact form](/contact). You may use the model form below, but you do not have to. It is enough that you send your message before the 14 days expire.

**What we do.** We refund you within 14 days of receiving your message, using the same payment method you paid with.

**If you asked us to start immediately.** Clarumen is no use to you sitting idle, so checkout asks you to confirm that we should begin supplying during the withdrawal period. If you make that request and then withdraw, you pay a proportionate amount for the time you actually had access and we refund the rest. If you did not make that request, you pay nothing at all.

**This right cannot be signed away.** Clarumen is a personalised digital *service* — the coach adapts to you, and every document is generated from your own data — so the exemption that lets one-off digital content waive withdrawal does not apply. Any term claiming otherwise would be void.

Withdrawal is different from cancellation. See the next section.

### Model withdrawal form

*Complete and return this only if you wish to withdraw. You are not required to use it.*

> To Carmelo Abramo (Clarumen), via the contact form at clarumen.com/contact:
>
> I hereby give notice that I withdraw from my contract for the supply of the following service: Clarumen [plan name].
>
> Ordered on: [date]
> Name: [your name]
> Email address on the account: [your email]
> Date: [today's date]

## Cancellation

**On the free plan there is nothing to cancel** — no subscription exists and no card is on file.

Once a plan is active, you can cancel it yourself at **Settings → Billing**, which opens our payment provider's portal. There you can cancel, change your card, and download invoices. Cancelling takes effect at the end of the period you have already paid for: your access continues until then, and the remainder of that period is not refunded.

That last sentence is about *cancellation*, and it does not limit the right of withdrawal above. Inside the first 14 days you may withdraw instead of cancelling, and a refund is due — in full, or proportionate if you asked us to start immediately.

Changing plans works both ways. An upgrade takes effect immediately and is charged pro-rata for the rest of the period. A downgrade takes effect at the end of the current period, so you keep what you have paid for.

If a plan was arranged with you directly (by invoice or bank transfer), tell us through [our contact form](/contact) and we will end it.

You may delete your account entirely (which also cancels any active subscription) at Settings → Delete account.

## Your content

You own the content you write into Clarumen (Career Base, achievements, positioning, coach messages, etc.). You grant us a limited licence to process it for the purpose of providing the service to you.

LLM-generated outputs (tailored CVs, cover letters, interview prep, coach responses) are yours to use as you see fit. They are not warranted as factually accurate; you must review them before submitting to any employer.

## Service availability

Clarumen is provided **as is** and **as available**. There is no service-level agreement. We aim for high uptime but make no guarantees. This does not affect your statutory rights as a consumer, including the right to a service performed with reasonable care.

If the service is unavailable, you can still export your data at any time (Settings → Data export). Your Career Base is portable JSON.

## Limitation of liability

To the maximum extent permitted by law, our total liability for any claim arising from your use of Clarumen is limited to the amount you paid us in the 12 months preceding the claim. Nothing here limits liability that cannot lawfully be limited, including for death or personal injury, fraud, or your mandatory rights as a consumer.

We are not liable for: lost job offers, missed deadlines, hiring decisions, or any consequential damages.

## Governing law

These terms are governed by the law of **the Netherlands**, without prejudice to any mandatory consumer-protection rights you have where you live. Disputes fall to the competent courts of that jurisdiction.

## Changes to these terms

We may update these terms. Material changes will be notified by email at least 30 days in advance. Continued use after the notice period constitutes acceptance.

## Contact

Reach us through [our contact form](/contact).

---

_Last updated: 2026-08-25. **Not legally-reviewed copy.** These terms were drafted against primary sources and current case law — see \`docs/24-legal-research.md\` — but a review by a qualified lawyer is still outstanding. If anything here conflicts with your mandatory consumer rights, those rights win._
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
