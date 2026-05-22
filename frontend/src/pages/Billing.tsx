import { useEffect, useState } from 'react'
import { Check } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'

export default function Billing() {
  const { t } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setAccount).catch(() => null)
  }, [])

  const status = account?.subscription_status ?? null

  const rawFeatures = t('landing.pricing.includes', { returnObjects: true })
  const features: string[] = Array.isArray(rawFeatures) ? rawFeatures : []
  const rawFaq = t('landing.faq.items', { returnObjects: true })
  const faqItems: Array<{ q: string; a: string }> = Array.isArray(rawFaq) ? rawFaq : []

  return (
    <PageContainer size="sm" className="space-y-10">
      <PageHeader
        title={t('billing.title')}
        actions={
          status && (
            <Badge variant={status === 'active' ? 'default' : 'secondary'}>
              {status === 'active' ? t('billing.statusActive') : t('billing.statusInactive')}
            </Badge>
          )
        }
        divider={false}
      />

      <div className="rounded-lg border border-hairline bg-card p-6 md:p-8 shadow-xs ring-1 ring-primary/20">
        <div className="flex items-start justify-between gap-4 mb-5">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground mb-1.5">
              {t('landing.pricing.name')}
            </p>
            <div className="flex items-baseline gap-1">
              <span className="text-display text-3xl md:text-4xl font-medium tracking-tight text-foreground">
                {t('landing.pricing.currencySymbol')}{t('landing.pricing.amount')}
              </span>
              <span className="text-sm text-muted-foreground">
                {t('landing.pricing.per')}
              </span>
            </div>
          </div>
          {status === 'active' && <Badge>{t('billing.currentPlan')}</Badge>}
        </div>

        <ul className="space-y-2.5 mb-7">
          {features.map((f) => (
            <li key={f} className="flex items-start gap-2.5 text-sm text-foreground">
              <Check className="h-4 w-4 text-primary mt-0.5 shrink-0" />
              <span className="leading-relaxed">{f}</span>
            </li>
          ))}
        </ul>

        <Button disabled title={t('billing.betaCtaTooltip')} className="w-full sm:w-auto">
          {t('billing.betaCta')}
        </Button>
        <p className="text-xs text-muted-foreground mt-3">
          {t('billing.betaNote')}
        </p>
      </div>

      <div>
        <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground mb-5">
          {t('billing.faqLabel')}
        </h2>
        <div className="space-y-6 divide-y divide-hairline">
          {faqItems.map(({ q, a }, i) => (
            <div key={q} className={i === 0 ? '' : 'pt-6'}>
              <p className="text-sm font-medium text-foreground mb-1.5 tracking-tight">{q}</p>
              <p className="text-sm leading-relaxed text-muted-foreground max-w-prose">{a}</p>
            </div>
          ))}
        </div>
      </div>
    </PageContainer>
  )
}
