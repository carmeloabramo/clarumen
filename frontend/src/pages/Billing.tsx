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
  const startCheckout = async (plan: PlanTier) => {
    if (plan === 'free' || plan === 'pro_annual') return
    setPending(plan)
    try {
      const { url } = await billingApi.checkout(plan as CheckoutPlan)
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
  const faqItems: Array<{ q: string; a: string }> = Array.isArray(rawFaq) ? rawFaq : []

  return (
    <PageContainer size="md" className="space-y-10">
      <PageHeader
        title={t('billing.title')}
        actions={
          // Skeleton while the account is in flight prevents the badge
          // popping in and shifting the header after load.
          account === null ? (
            <Skeleton className="h-5 w-16" />
          ) : (
            status && (
              <Badge variant={status === 'active' ? 'default' : 'secondary'}>
                {status === 'active' ? t('billing.statusActive') : t('billing.statusInactive')}
              </Badge>
            )
          )
        }
        divider={false}
      />

      <div className="grid gap-6 md:grid-cols-3">
        <PlanCard tier="free" currentTier={currentTier} onCtaClick={handleUpgradeClick} />
        <PlanCard
          tier="proMonthly"
          currentTier={currentTier}
          onCtaClick={handleUpgradeClick}
          onCheckout={startCheckout}
          pending={pending === 'pro_monthly'}
        />
        <PlanCard
          tier="proQuarterly"
          featured
          currentTier={currentTier}
          onCtaClick={handleUpgradeClick}
          onCheckout={startCheckout}
          pending={pending === 'pro_quarterly'}
        />
      </div>

      {SHOW_PRICES && (
        <p className="text-center text-[13px] text-foreground/85 max-w-[60ch] mx-auto">
          {t('billing.priceAnchor')}
        </p>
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
