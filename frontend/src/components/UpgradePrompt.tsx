import { Sparkles } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { type QuotaError } from '../lib/quotaErrors'
import { SHOW_PRICES } from '@/lib/pricing'
import PaySurvey from './PaySurvey'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/**
 * Shown when a free account hits a free-tier allowance (lifetime since 0197).
 * While prices are hidden (the beta) it asks "would you pay?" instead.
 *
 * Deliberately **not** `variant="destructive"`. Hitting a plan limit is not an
 * error — the user did nothing wrong and nothing is broken. Rendering it red
 * teaches people the product is fragile at exactly the moment we want them
 * considering an upgrade. Same reasoning that moved `insufficient_depth` off
 * destructive in `CoachErrorBanner`.
 *
 * The message names the specific wall ("1 tailored application this month")
 * rather than upselling generically, because a concrete limit is what someone
 * weighs an upgrade against.
 */
export default function UpgradePrompt({
  error,
  className,
}: {
  error: QuotaError
  className?: string
}) {
  const { t } = useTranslation()
  if (!SHOW_PRICES) {
    // Beta (no plans for sale): ask whether they'd pay instead of linking to
    // a plans page that has nothing to buy.
    return (
      <Alert variant="default" className={cn('bg-muted/40 border-hairline', className)}>
        <Sparkles className="h-4 w-4 text-primary" aria-hidden="true" />
        <AlertDescription className="space-y-3">
          <p className="text-foreground">
            {error.message}{' '}
            <span className="text-muted-foreground">{t('quota.notRenewed')}</span>
          </p>
          <PaySurvey triggerKind={error.kind} />
        </AlertDescription>
      </Alert>
    )
  }
  return (
    <Alert variant="default" className={cn('bg-muted/40 border-hairline', className)}>
      <Sparkles className="h-4 w-4 text-primary" aria-hidden="true" />
      <AlertDescription className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <span className="text-foreground">
          {error.message}{' '}
          <span className="text-muted-foreground">{t('quota.notRenewed')}</span>
        </span>
        <Button asChild size="sm" className="shrink-0 self-start sm:self-auto">
          <Link to="/billing">{t('quota.cta')}</Link>
        </Button>
      </AlertDescription>
    </Alert>
  )
}
