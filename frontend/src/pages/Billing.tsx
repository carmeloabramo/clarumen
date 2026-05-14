import { useEffect, useState } from 'react'
import { Check } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

export default function Billing() {
  const { t } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setAccount).catch(() => null)
  }, [])

  const status = account?.subscription_status ?? null

  const rawFeatures = t('landing.features', { returnObjects: true })
  const features: string[] = Array.isArray(rawFeatures) ? rawFeatures : []
  const rawFaq = t('landing.faq.items', { returnObjects: true })
  const faqItems: Array<{ q: string; a: string }> = Array.isArray(rawFaq) ? rawFaq : []

  return (
    <div className="p-6 max-w-2xl mx-auto space-y-10">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold text-foreground">{t('billing.title')}</h1>
        {status && (
          <Badge variant={status === 'active' ? 'default' : 'secondary'}>
            {status === 'active' ? t('billing.statusActive') : t('billing.statusInactive')}
          </Badge>
        )}
      </div>

      <Card>
        <CardContent className="p-6">
          <div className="flex items-start justify-between mb-4 gap-4">
            <div>
              <p className="text-xs uppercase tracking-wide text-muted-foreground mb-1">{t('landing.pricing.planName')}</p>
              <div className="text-3xl font-semibold text-foreground">
                {t('landing.pricing.price')}
                <span className="text-base font-normal text-muted-foreground">{t('landing.pricing.perMonth')}</span>
              </div>
            </div>
            {status === 'active' && <Badge>{t('billing.currentPlan')}</Badge>}
          </div>

          <ul className="space-y-2 mb-6">
            {features.map((f) => (
              <li key={f} className="flex items-start gap-2 text-sm text-foreground">
                <Check className="h-4 w-4 text-primary mt-0.5 shrink-0" />
                {f}
              </li>
            ))}
          </ul>

          <Button asChild>
            <a href="mailto:hello@clarumen.com?subject=Manage%20Clarumen%20subscription">
              {status === 'active' ? t('billing.manage') : t('billing.getStarted')}
            </a>
          </Button>
          <p className="text-xs text-muted-foreground mt-3">
            {t('billing.paymentNote')}
          </p>
        </CardContent>
      </Card>

      <div>
        <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide mb-4">
          {t('billing.faqLabel')}
        </h2>
        <div className="space-y-5">
          {faqItems.map(({ q, a }) => (
            <div key={q}>
              <p className="text-sm font-medium text-foreground mb-1">{q}</p>
              <p className="text-sm text-muted-foreground">{a}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
