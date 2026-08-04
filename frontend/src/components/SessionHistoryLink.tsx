import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'

/**
 * "Saved in your session history →" affordance rendered under a program
 * synthesis (P1). Program outputs used to evaporate on navigation —
 * re-reaching them meant re-satisfying the trigger condition. This names
 * the permanent home the moment the artifact exists.
 */
export default function SessionHistoryLink({
  sessionId,
  className,
}: {
  sessionId: string
  className?: string
}) {
  const { t } = useTranslation()
  return (
    <p className={cn('text-xs text-muted-foreground', className)}>
      <Link
        to={`/coach/sessions/${sessionId}`}
        className="underline underline-offset-2 decoration-muted-foreground/40 hover:text-primary hover:decoration-primary transition-colors"
      >
        {t('coachHistory.savedInHistory')} <span aria-hidden>→</span>
      </Link>
    </p>
  )
}
