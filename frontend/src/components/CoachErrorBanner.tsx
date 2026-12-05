import { AlertTriangle, Info, Sparkles } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { type CoachError } from '../lib/coachErrors'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { cn } from '@/lib/utils'
import { SHOW_PRICES } from '@/lib/pricing'
import PaySurvey from './PaySurvey'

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
  const supportive = error.kind === 'distress_detected'
  // insufficient_depth is coaching guidance ("keep talking"), not an error.
  // Neutral muted style so it doesn't contradict the coach's synthesis offer.
  const coaching = error.kind === 'insufficient_depth'
  // A plan limit is not a failure — same reasoning as `coaching` above.
  const quota = error.kind === 'quota_exceeded'
  // app_help is a pointer, not a refusal: same calm surface as `coaching`.
  const appHelp = error.kind === 'app_help'
  const Icon = quota ? Sparkles : informational || supportive || coaching || appHelp ? Info : AlertTriangle
  return (
    <Alert
      variant={quota || informational || supportive || coaching || appHelp ? 'default' : 'destructive'}
      className={cn(
        className,
        error.kind === 'off_topic' && 'bg-attention/20 border-attention/40 text-foreground',
        error.kind === 'budget_exceeded' && 'bg-muted/40 border-hairline text-foreground',
        // distress_detected: calm accent surface, never red — the safe-messaging
        // guidelines require a supportive tone, not an error treatment.
        error.kind === 'distress_detected' && 'bg-accent/40 border-primary/20 text-foreground',
        error.kind === 'insufficient_depth' && 'bg-muted/40 border-hairline text-foreground',
        quota && 'bg-muted/40 border-hairline text-foreground',
        appHelp && 'bg-muted/40 border-hairline text-foreground',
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
        {appHelp && (
          <Link to="/help" className="underline font-medium shrink-0">
            {t('careerCoach.errors.appHelpCta')}
          </Link>
        )}
        {quota && SHOW_PRICES && (
          <Link to="/billing" className="underline font-medium shrink-0">
            {t('quota.cta')}
          </Link>
        )}
      </AlertDescription>
      {quota && !SHOW_PRICES && (
        <PaySurvey triggerKind="coach_sessions" className="mt-3" />
      )}
    </Alert>
  )
}
