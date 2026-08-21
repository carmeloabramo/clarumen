import { Sparkles } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { type QuotaError } from '../lib/quotaErrors'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/**
 * Shown when a free account hits a monthly quota.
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
  return (
    <Alert variant="default" className={cn('bg-muted/40 border-hairline', className)}>
      <Sparkles className="h-4 w-4 text-primary" aria-hidden="true" />
      <AlertDescription className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <span className="text-foreground">
          {error.message}{' '}
          <span className="text-muted-foreground">{t('quota.resetsMonthly')}</span>
        </span>
        <Button asChild size="sm" className="shrink-0 self-start sm:self-auto">
          <Link to="/billing">{t('quota.cta')}</Link>
        </Button>
      </AlertDescription>
    </Alert>
  )
}
