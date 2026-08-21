import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { cn } from '@/lib/utils'

export type SynthesisPhase = 'analysing' | 'drafting'

type Props = {
  /** Which half of the call we're in. Flip to 'drafting' on the first SSE delta. */
  phase: SynthesisPhase
  /** `Date.now()` captured when the request was fired. */
  startedAt: number
  className?: string
}

function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const mins = Math.floor(total / 60)
  const secs = total % 60
  return `${mins}:${String(secs).padStart(2, '0')}`
}

/**
 * Progress panel for coach synthesis — the one call in the product that
 * legitimately runs 90-250s (see `api/coach.py::synthesize_session`).
 *
 * Why this exists: a user reported synthesis "not working" on 2026-08-21. It
 * was working. She fired three requests in three minutes (~100s, ~65s, then let
 * the third finish), because a static spinner for 100+ seconds reads as hung.
 * Each abandoned attempt burned the most expensive call we make. The panel that
 * already existed on CareerCoach warned "this usually takes a few minutes" and
 * she still bailed twice — the missing thing was not the warning, it was any
 * evidence that something was happening.
 *
 * Two signals, both honest:
 *
 * - **Elapsed time.** The primary one, because it ticks even while the model is
 *   silent. Which it is, for a long time: `call_stream` yields from
 *   `stream.text_stream`, so *thinking* tokens produce no deltas at all. The
 *   connection is alive and the model is working, but nothing arrives until it
 *   starts writing prose.
 * - **Phase.** `analysing` until the first delta lands, `drafting` after. That
 *   transition is free — every caller already receives these deltas and throws
 *   them away (synthesis output is JSON, not displayable prose), so reading
 *   them as a liveness signal costs nothing and adds a real state change the
 *   user can see.
 *
 * Deliberately no progress bar: there is no known total, so any bar would be
 * invented, and an invented bar that stalls at 80% is worse than a counter.
 *
 * Accessibility: the phase text is the live region; the ticking counter is
 * `aria-hidden`. A per-second update inside `aria-live` would flood a screen
 * reader with announcements — the counter is decoration, the phase is the news.
 */
export default function SynthesisProgress({ phase, startedAt, className }: Props) {
  const { t } = useTranslation()
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  const elapsed = formatElapsed(now - startedAt)

  return (
    <div
      className={cn(
        'mx-auto max-w-2xl rounded-lg border border-primary/20 bg-primary/5 px-4 py-3 flex items-start gap-3',
        className,
      )}
    >
      <Loader2 className="h-4 w-4 animate-spin text-primary mt-0.5 shrink-0" aria-hidden />
      <div className="text-sm min-w-0">
        {/* Live region: phase changes only, so a screen reader hears two
            announcements over the whole call rather than one per second. */}
        <div role="status" aria-live="polite">
          <p className="font-medium text-foreground">{t(`synthesis.${phase}.title`)}</p>
          <p className="text-[13px] text-muted-foreground mt-0.5">
            {t(`synthesis.${phase}.body`)}
          </p>
        </div>
        <p className="text-[13px] text-muted-foreground mt-1 tabular-nums" aria-hidden>
          {t('synthesis.elapsed', { time: elapsed })}
        </p>
      </div>
    </div>
  )
}
