import { AlertTriangle, Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { type CoachError } from '../lib/coachErrors'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { cn } from '@/lib/utils'

/** Shared coach error banner (extracted 2026-06-06 from two divergent
 * copies in CareerCoach.tsx and CoachChat.tsx; standardised on the sage
 * tokens — the CoachChat copy still carried pre-sage raw amber classes).
 * Budget-exceeded is informational, not an error. Off-topic and
 * session-cap are advisory. */
export default function CoachErrorBanner({
  error,
  onStartFresh,
  className,
}: {
  error: CoachError
  onStartFresh?: () => void
  className?: string
}) {
  const { t } = useTranslation()
  const informational = error.kind === 'budget_exceeded'
  const Icon = informational ? Info : AlertTriangle
  return (
    <Alert
      variant={informational ? 'default' : 'destructive'}
      className={cn(
        className,
        error.kind === 'off_topic' && 'bg-attention/20 border-attention/40 text-foreground',
        error.kind === 'budget_exceeded' && 'bg-muted/40 border-hairline text-foreground',
      )}
    >
      <Icon className="h-4 w-4" />
      <AlertDescription className="flex items-center justify-between gap-3">
        <span>{error.message}</span>
        {error.kind === 'session_cap' && onStartFresh && (
          <button onClick={onStartFresh} className="underline font-medium shrink-0">
            {t('coachChat.startFresh')}
          </button>
        )}
      </AlertDescription>
    </Alert>
  )
}
