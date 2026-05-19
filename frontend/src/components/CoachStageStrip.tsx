import { useTranslation } from 'react-i18next'
import type { CoachStage } from '../types'
import { cn } from '@/lib/utils'

const STAGES: ReadonlyArray<Exclude<CoachStage, 'other'>> = [
  'goal',
  'reality',
  'options',
  'will',
] as const

type Props = {
  /** Stage the coach is currently in — `null` or `'other'` greys
   * all four chips equally. Driven by the `<<stage:LABEL>>` sentinel
   * the LLM emits per turn (migration 0063). `null` is the only
   * "no signal" value: `lastAssistantStage()` returns `CoachStage | null`
   * and the backend's `current_stage` field is `null`-not-undefined,
   * so the prop is intentionally narrower than the call-site union. */
  currentStage: CoachStage | null
  className?: string
}

export default function CoachStageStrip({ currentStage, className }: Props) {
  const { t } = useTranslation()
  // `other` is the explicit "this turn was not a GROW move" signal
  // (crisis handoff, scope refusal, etc.). Treat it identically to
  // null for the strip's rendering — both grey all chips.
  const muted = currentStage == null || currentStage === 'other'

  return (
    <div
      className={cn('flex items-center gap-1.5', className)}
      role="status"
      aria-label={t('coachChat.stages.ariaLabel')}
    >
      {STAGES.map((stage, idx) => {
        const active = !muted && stage === currentStage
        return (
          <div key={stage} className="flex items-center gap-1.5">
            <span
              className={cn(
                'px-2.5 py-0.5 rounded-full text-[11px] font-medium tabular-nums transition-colors',
                active
                  ? 'bg-primary/10 text-primary border border-primary/30'
                  : 'bg-muted/40 text-muted-foreground border border-transparent',
                muted && 'opacity-50',
              )}
            >
              {t(`coachChat.stages.${stage}`)}
            </span>
            {idx < STAGES.length - 1 && (
              <span
                className={cn(
                  'text-muted-foreground/40 text-xs select-none',
                  muted && 'opacity-50',
                )}
                aria-hidden
              >
                →
              </span>
            )}
          </div>
        )
      })}
    </div>
  )
}
