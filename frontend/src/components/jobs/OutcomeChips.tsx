import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { X } from 'lucide-react'
import { toast } from 'sonner'
import { jobsApi } from '../../api'
import type { Job, JobStatus, OutcomeReason, PassDriver } from '../../types'
import { PASS_DRIVERS, reasonsForStatus } from '../../lib/outcomes'
import { getLocalFlag, setLocalFlag } from '../../lib/localFlags'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

/**
 * The inline outcome row (plan Step 1, 2026-09-06). Renders inside a card
 * that just reached Closed / Offer and has no reason yet: one question,
 * 2–5 chips ordered so the transition's likely reason comes first. No
 * modal, nothing blocks — ignoring it costs nothing, and a small × collapses
 * it to a "+ outcome" link remembered per job (localStorage, the
 * multi-offer-banner precedent).
 *
 * Every pointer event stops at this row so a tap never starts a drag or a
 * card navigation. Chips are ≥44px tall on touch (min-h-11 below `sm`).
 */

// Literal-key maps (docs/04-frontend.md dynamic-key rule): a reason added
// without a locale key trips a TS error here, not a blank chip in prod.
export const OUTCOME_REASON_KEYS = {
  passed: 'jobs.outcome.reasons.passed',
  withdrew: 'jobs.outcome.reasons.withdrew',
  no_reply: 'jobs.outcome.reasons.no_reply',
  after_cv: 'jobs.outcome.reasons.after_cv',
  after_interview: 'jobs.outcome.reasons.after_interview',
  accepted: 'jobs.outcome.reasons.accepted',
  declined: 'jobs.outcome.reasons.declined',
} as const satisfies Record<OutcomeReason, string>

export const PASS_DRIVER_KEYS = {
  fit: 'jobs.outcome.drivers.fit',
  compensation: 'jobs.outcome.drivers.compensation',
  location: 'jobs.outcome.drivers.location',
  energy: 'jobs.outcome.drivers.energy',
  timing: 'jobs.outcome.drivers.timing',
  other: 'jobs.outcome.drivers.other',
} as const satisfies Record<PassDriver, string>

const SKIP_KEY = (jobId: string) => `clarumen_outcome_skipped_${jobId}`

type Props = {
  jobId: string
  status: JobStatus
  /** The column the card came from, when known — orders the chips. */
  prevStatus?: JobStatus | null
  /** Called with the updated job after a successful write. */
  onRecorded: (job: Job) => void
  /** Tighter typography for the board card. */
  compact?: boolean
  /** Hide the × (the Home open-loops list has its own 30-day window). */
  noSkip?: boolean
  /** Lead with this reason regardless of prevStatus (the decision bar's "Pass"). */
  leadReason?: OutcomeReason
  className?: string
}

const stop = (e: React.SyntheticEvent) => {
  e.stopPropagation()
}

export default function OutcomeChips({
  jobId,
  status,
  prevStatus,
  onRecorded,
  compact = false,
  noSkip = false,
  leadReason,
  className,
}: Props) {
  const { t } = useTranslation()
  const [skipped, setSkipped] = useState(() => !noSkip && getLocalFlag(SKIP_KEY(jobId)) !== null)
  const [chosen, setChosen] = useState<OutcomeReason | null>(null)
  const [driver, setDriver] = useState<PassDriver | null>(null)
  const [noteOpen, setNoteOpen] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  let reasons = reasonsForStatus(status, prevStatus)
  if (leadReason && reasons.includes(leadReason)) {
    reasons = [leadReason, ...reasons.filter((r) => r !== leadReason)]
  }
  if (reasons.length === 0) return null

  const write = async (reason: OutcomeReason, passDriver: PassDriver | null, text: string) => {
    setBusy(true)
    try {
      const job = await jobsApi.setOutcome(jobId, {
        outcome_reason: reason,
        pass_driver: reason === 'passed' ? passDriver : null,
        outcome_note: text.trim() || null,
      })
      onRecorded(job)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const pick = (reason: OutcomeReason) => {
    setChosen(reason)
    // `passed` earns one more optional tap (the driver); everything else
    // records immediately and offers the note afterwards via the card.
    if (reason !== 'passed') void write(reason, null, note)
  }

  const chip = (label: string, active: boolean, onClick: () => void) => (
    <button
      key={label}
      type="button"
      disabled={busy}
      onClick={(e) => { stop(e); onClick() }}
      onPointerDown={stop}
      onKeyDown={(e) => { if (e.key === ' ' || e.key === 'Enter') e.stopPropagation() }}
      className={cn(
        'inline-flex items-center rounded-full border px-2.5 min-h-11 sm:min-h-7 text-xs transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1',
        active
          ? 'border-primary bg-accent text-accent-foreground font-semibold'
          : 'border-hairline bg-background text-foreground hover:border-primary/50 hover:bg-accent/40',
        busy && 'opacity-60',
      )}
    >
      {label}
    </button>
  )

  if (skipped) {
    return (
      <button
        type="button"
        onClick={(e) => { stop(e); setSkipped(false) }}
        onPointerDown={stop}
        className={cn('text-xs text-muted-foreground hover:text-primary underline-offset-2 hover:underline', className)}
      >
        + {t('jobs.outcome.add')}
      </button>
    )
  }

  return (
    <div
      className={cn('space-y-2', className)}
      onClick={stop}
      onPointerDown={stop}
      data-outcome-chips
    >
      <div className="flex items-center justify-between gap-2">
        <p className={cn('text-muted-foreground', compact ? 'text-xs' : 'text-sm')}>
          {chosen === 'passed' ? t('jobs.outcome.passDriverPrompt') : t('jobs.outcome.prompt')}
        </p>
        {!noSkip && chosen === null && (
          <button
            type="button"
            onClick={(e) => { stop(e); setLocalFlag(SKIP_KEY(jobId)); setSkipped(true) }}
            onPointerDown={stop}
            aria-label={t('jobs.outcome.skip')}
            className="text-faint hover:text-foreground p-1 -m-1"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
      {chosen !== 'passed' ? (
        <div className="flex flex-wrap gap-1.5">
          {reasons.map((r) => chip(t(OUTCOME_REASON_KEYS[r]), chosen === r, () => pick(r)))}
        </div>
      ) : (
        <>
          <div className="flex flex-wrap gap-1.5">
            {PASS_DRIVERS.map((d) => chip(t(PASS_DRIVER_KEYS[d]), driver === d, () => setDriver(d)))}
          </div>
          {noteOpen ? (
            <Textarea
              value={note}
              onChange={(e) => setNote(e.target.value.slice(0, 200))}
              onPointerDown={stop}
              onKeyDown={(e) => e.stopPropagation()}
              rows={2}
              placeholder={t('jobs.outcome.notePlaceholder')}
              className="text-sm"
            />
          ) : (
            <button
              type="button"
              onClick={(e) => { stop(e); setNoteOpen(true) }}
              onPointerDown={stop}
              className="text-xs text-muted-foreground hover:text-primary underline-offset-2 hover:underline"
            >
              {t('jobs.outcome.addNote')}
            </button>
          )}
          <div className="flex gap-2">
            <Button size="sm" disabled={busy} onClick={(e) => { stop(e); void write('passed', driver, note) }} onPointerDown={stop}>
              {t('jobs.outcome.record')}
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={(e) => { stop(e); setChosen(null); setDriver(null) }} onPointerDown={stop}>
              {t('common.back')}
            </Button>
          </div>
        </>
      )}
    </div>
  )
}

/** The recorded outcome, as one quiet chip: "Passed · fit", "No reply", … */
export function OutcomeLabel({
  reason,
  driver,
  className,
}: {
  reason: OutcomeReason
  driver?: PassDriver | null
  className?: string
}) {
  const { t } = useTranslation()
  const candidate = reason === 'passed' || reason === 'withdrew' || reason === 'declined'
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap',
        candidate ? 'bg-accent text-accent-foreground' : 'bg-secondary text-muted-foreground',
        className,
      )}
    >
      {t(OUTCOME_REASON_KEYS[reason])}
      {reason === 'passed' && driver && (
        <span className="text-muted-foreground font-normal">&nbsp;· {t(PASS_DRIVER_KEYS[driver])}</span>
      )}
    </span>
  )
}
