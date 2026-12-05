import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, billingApi, type CheckoutPlan } from '../api'
import { toast } from 'sonner'
import { Account } from '../types'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { PlanCard, type PlanTier } from '@/components/marketing/PlanCard'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import { SHOW_PRICES } from '@/lib/pricing'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'

/** Plan → its display name in the pricing copy. Literal keys so the typed
 * i18n augmentation validates each leaf (docs/04-frontend.md dynamic-key
 * rule). `pro_annual` is retired but anyone still holding it must render. */
const PLAN_NAME_KEY = {
  free: 'landing.pricing.tiers.free.name',
  pro_monthly: 'landing.pricing.tiers.proMonthly.name',
  pro_quarterly: 'landing.pricing.tiers.proQuarterly.name',
  pro_annual: 'landing.pricing.tiers.proQuarterly.name',
} as const satisfies Record<PlanTier, string>

export default function Billing() {
  const { t } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setAccount).catch(() => null)
  }, [])

  const status = account?.subscription_status ?? null
  const currentTier: PlanTier | null = account?.plan_tier ?? null

  // B18 funnel — fire-and-forget on every paid-tier CTA click. The free CTA
  // isn't an upgrade (user is either already free or downgrading) so skip it.
  // Errors are swallowed: a funnel-event drop never gates a navigation.
  const handleUpgradeClick = (plan: PlanTier) => {
    if (plan === 'free') return
    api.post('/funnel/upgrade-click', { plan, source: 'billing_page' }).catch(() => {})
  }

  // Full-page navigation, not a fetch: Stripe Checkout is its own hosted page.
  // `pending` blocks a second click — a Checkout session is created per click,
  // and an impatient double-tap would leave an orphaned one behind.
  const [pending, setPending] = useState<PlanTier | null>(null)

  // Art. 8(8) CRD express request. CJEU Sky Österreich (C-234/25, 2026-07-09)
  // makes a personalised subscription a digital SERVICE, so the Art. 16(m)
  // waiver most SaaS checkouts use is unavailable and the 14-day withdrawal
  // right survives every purchase. What this checkbox buys is not the waiver —
  // it is the difference between refunding a withdrawing customer pro-rata
  // (Art. 14(3)) and refunding them in full however much they used
  // (Art. 14(4)(a)). Unticked by default, and it must stay that way: a
  // pre-ticked box is not an express request.
  // Full reasoning: docs/24-legal-research.md §1.
  const [immediatePerformance, setImmediatePerformance] = useState(false)

  const startCheckout = async (plan: PlanTier) => {
    if (plan === 'free' || plan === 'pro_annual') return
    // Belt-and-braces: the CTA is already disabled without it and the backend
    // 422s, but a checkout must never start from this page unrequested.
    if (!immediatePerformance) return
    setPending(plan)
    try {
      const { url } = await billingApi.checkout(plan as CheckoutPlan, immediatePerformance)
      window.location.href = url
    } catch (e) {
      setPending(null)
      toast.error(e instanceof Error ? e.message : t('billing.checkoutFailed'))
    }
  }

  // Billing-specific FAQ, deliberately NOT the landing array: /billing is
  // read by someone deciding whether to pay, and asks mechanical questions
  // (cancellation, proration, what the pass does) that have no place on the
  // marketing homepage. Every answer here is checkable against
  // services/billing.py — keep it that way.
  const rawFaq = t('billing.faq.items', { returnObjects: true })
  // Indices of payment-only entries (cancel, pro-rate, invoices, failed
  // payment) — nothing can be paid for during the free beta.
  const PAYMENT_FAQ = new Set([0, 1, 4, 5])
  const faqItems: Array<{ q: string; a: string }> = (Array.isArray(rawFaq) ? rawFaq : []).filter(
    (_, i) => SHOW_PRICES || !PAYMENT_FAQ.has(i),
  )

  return (
    <PageContainer size="md" className="space-y-10">
      <PageHeader title={t('billing.title')} description={t('billing.subtitle')} divider={false} />

      {/* Status bar (2026-09-06 canvas): what you are on, and the one line
          that anchors the prices — previously a bare badge in the header and
          a stray paragraph after the withdrawal block. */}
      <div className="-mt-4 flex flex-col gap-2 rounded-lg border border-hairline bg-card px-5 py-4 shadow-xs md:flex-row md:items-center md:justify-between md:gap-6">
        <div className="flex items-center gap-2.5 text-sm">
          <span className="font-medium text-foreground">{t('billing.planLabel')}</span>
          {account === null ? (
            <Skeleton className="h-5 w-16" />
          ) : (
            status && (
              <Badge variant={status === 'active' ? 'default' : 'secondary'}>
                {status === 'active' ? t('billing.statusActive') : t('billing.statusInactive')}
              </Badge>
            )
          )}
          {account !== null && (
            <span className="text-muted-foreground">{t(PLAN_NAME_KEY[currentTier ?? 'free'])}</span>
          )}
        </div>
        {SHOW_PRICES && (
          <p className="text-sm leading-relaxed text-muted-foreground md:text-right">
            {t('billing.priceAnchor')}
          </p>
        )}
      </div>

      <div className="grid gap-6 md:grid-cols-3">
        <PlanCard tier="free" currentTier={currentTier} onCtaClick={handleUpgradeClick} />
        <PlanCard
          tier="proMonthly"
          currentTier={currentTier}
          onCtaClick={handleUpgradeClick}
          onCheckout={startCheckout}
          consentPending={!immediatePerformance}
          pending={pending === 'pro_monthly'}
        />
        <PlanCard
          tier="proQuarterly"
          featured
          hideBadge={!SHOW_PRICES}
          currentTier={currentTier}
          onCtaClick={handleUpgradeClick}
          onCheckout={startCheckout}
          consentPending={!immediatePerformance}
          pending={pending === 'pro_quarterly'}
        />
      </div>

      {/* Art. 6(1)(h) pre-contractual information + the Art. 8(8) express
          request. Rendered only when checkout is actually reachable — before
          SHOW_PRICES the CTAs read "Free during beta" and there is no contract
          to withdraw from, so this block would be describing a right nobody
          can yet exercise. */}
      {SHOW_PRICES && (
        <div className="rounded-xl border border-hairline bg-muted/30 p-5 max-w-[68ch] mx-auto space-y-3">
          <h2 className="t-section text-foreground">{t('billing.withdrawal.title')}</h2>
          <p className="text-[13px] leading-relaxed text-foreground/85">
            {t('billing.withdrawal.body')}
          </p>
          <p className="text-[13px] leading-relaxed text-muted-foreground">
            {t('billing.withdrawal.vsCancelling')}
          </p>
          <div className="flex items-start gap-3 pt-1">
            <Checkbox
              id="immediate-performance"
              checked={immediatePerformance}
              onCheckedChange={(v) => setImmediatePerformance(v === true)}
              className="mt-0.5"
            />
            <Label
              htmlFor="immediate-performance"
              className="text-[13px] leading-relaxed font-normal text-foreground cursor-pointer"
            >
              {t('billing.withdrawal.checkbox')}
            </Label>
          </div>
        </div>
      )}

      {faqItems.length > 0 && (
        <div>
          <h2 className="t-section text-foreground mb-4">
            {t('billing.faqLabel')}
          </h2>
          <Accordion
            type="single"
            collapsible
            defaultValue="faq-0"
            className="divide-y divide-hairline border-y border-hairline"
          >
            {faqItems.map(({ q, a }, i) => (
              <AccordionItem key={q} value={`faq-${i}`} className="border-none py-1">
                <AccordionTrigger className="text-sm font-medium tracking-tight text-foreground hover:no-underline py-4 text-left">
                  {q}
                </AccordionTrigger>
                <AccordionContent className="text-sm leading-relaxed text-muted-foreground pb-5">
                  {a}
                </AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </div>
      )}
    </PageContainer>
  )
}
