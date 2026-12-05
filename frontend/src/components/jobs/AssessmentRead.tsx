import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, ChevronDown, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { jobsApi } from '../../api'
import type { AssessmentGap, Job, JobDetail, PassDriver } from '../../types'
import { openRoleFitSession } from '../../lib/roleFitSession'
import { PASS_DRIVERS } from '../../lib/outcomes'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { PASS_DRIVER_KEYS } from './OutcomeChips'

/**
 * The four-block read (plan Step 1, from Journey v3 screen 07): what the
 * assessment says, the one thing to be honest about, three summary rows
 * that expand in place, and a decision bar. Built from `assessment_json`
 * only — no schema change, no new call. The full report (AssessmentView)
 * sits under a disclosure below this.
 */
type Props = {
  job: JobDetail
  onChange: (job?: Job) => void
}

const SEVERITY_RANK: Record<AssessmentGap['severity'], number> = { blocker: 0, soft: 1, nice_to_have: 2 }

export default function AssessmentRead({ job, onChange }: Props) {
  const { t } = useTranslation()
  const nav = useNavigate()
  const a = job.assessment_json
  const [open, setOpen] = useState<'matches' | 'gaps' | 'signals' | null>(null)
  const [passing, setPassing] = useState(false)
  const [driver, setDriver] = useState<PassDriver | null>(null)
  const [busy, setBusy] = useState<'pass' | 'coach' | 'apply' | null>(null)
  if (!a) return null

  const gapsSorted = [...a.gaps].sort((x, y) => SEVERITY_RANK[x.severity] - SEVERITY_RANK[y.severity])
  const honest = gapsSorted.find((g) => g.severity === 'blocker') ?? gapsSorted.find((g) => g.severity === 'soft') ?? null
  const otherGaps = gapsSorted.filter((g) => g !== honest)
  const clean = a.matches.filter((m) => m.strength === 'strong')
  const decided = job.status === 'rejected' || job.status === 'offer' || job.status === 'applied' || job.status === 'interview'

  const setStatus = async (kind: 'pass' | 'apply') => {
    setBusy(kind)
    try {
      const updated = await jobsApi.setStatus(job.id, kind === 'pass'
        ? { status: 'rejected', outcome_reason: 'passed', pass_driver: driver }
        : { status: 'applied' })
      toast.success(kind === 'pass' ? t('jobs.assessment.read.passedToast') : t('jobs.assessment.read.appliedToast'))
      onChange(updated)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(null)
      setPassing(false)
    }
  }

  const talk = async () => {
    setBusy('coach')
    try {
      await openRoleFitSession(job, nav)
    } catch (e) {
      toast.error((e as Error).message)
      setBusy(null)
    }
  }

  const row = (key: 'matches' | 'gaps' | 'signals', label: string, count: number, body: React.ReactNode) => (
    <div className="border-t border-hairline first:border-t-0">
      <button
        type="button"
        onClick={() => setOpen(open === key ? null : key)}
        aria-expanded={open === key}
        className="flex w-full items-center justify-between gap-3 py-2.5 text-left text-sm text-foreground hover:text-primary transition-colors"
      >
        <span>{label}</span>
        <ChevronDown className={cn('h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform', open === key && 'rotate-180')} aria-hidden />
      </button>
      {open === key && count > 0 && <div className="pb-3 space-y-1.5">{body}</div>}
    </div>
  )

  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-5 space-y-5">
        {/* 1. The read */}
        <section>
          <p className="eyebrow mb-2">{t('jobs.assessment.read.heading')}</p>
          {a.overall.headline && <p className="text-[17px] font-semibold leading-snug text-foreground">{a.overall.headline}</p>}
          <p className="mt-2 text-sm text-foreground leading-relaxed">{a.overall.rationale.split(/\n\s*\n/)[0]}</p>
          <p className="mt-2 text-xs text-muted-foreground">
            {t('jobs.assessment.read.evidenceLine', { score: a.overall.fit_score })}
          </p>
        </section>

        {/* 2. The one thing to be honest about */}
        {honest && (
          <section className="rounded-lg border-l-4 border-attention bg-attention-tint px-4 py-3">
            <p className="eyebrow mb-1 flex items-center gap-1.5 text-attention">
              <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
              {t('jobs.assessment.read.honestHeading')}
            </p>
            <p className="text-sm font-medium text-foreground">{honest.requirement}</p>
            <p className="mt-1 text-sm text-foreground/90">{honest.what_is_missing}</p>
            {honest.mitigation && (
              <p className="mt-1.5 text-xs text-muted-foreground">
                <span className="font-medium text-foreground">{t('jobs.assessment.mitigation')}</span> {honest.mitigation}
              </p>
            )}
          </section>
        )}

        {/* 3. Three rows, expand in place */}
        <section>
          {row('matches', t('jobs.assessment.read.cleanFit', { count: clean.length, total: a.matches.length }), clean.length,
            clean.map((m, i) => <p key={i} className="text-sm text-foreground">· {m.requirement}</p>))}
          {row('gaps', t('jobs.assessment.read.otherGaps', { count: otherGaps.length }), otherGaps.length,
            otherGaps.map((g, i) => (
              <p key={i} className="text-sm text-foreground">
                · {g.requirement} <span className="text-muted-foreground">— {g.what_is_missing}</span>
              </p>
            )))}
          {row('signals', t('jobs.assessment.read.worthProbing', { count: a.hidden_signals.length }), a.hidden_signals.length,
            a.hidden_signals.map((s, i) => <p key={i} className="text-sm text-foreground">· {s}</p>))}
        </section>

        {/* 4. The decision bar — hidden once the role has moved on */}
        {!decided && !passing && (
          <section className="flex flex-wrap gap-2 pt-1">
            <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => setPassing(true)}>
              {t('jobs.assessment.read.pass')}
            </Button>
            <Button variant="outline" size="sm" disabled={busy !== null} onClick={talk}>
              {busy === 'coach' && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {t('jobs.assessment.read.talk')}
            </Button>
            <Button size="sm" disabled={busy !== null} onClick={() => setStatus('apply')}>
              {busy === 'apply' && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {t('jobs.assessment.read.apply')}
            </Button>
          </section>
        )}
        {!decided && passing && (
          <section className="space-y-2 pt-1">
            <p className="text-sm text-muted-foreground">{t('jobs.outcome.passDriverPrompt')}</p>
            <div className="flex flex-wrap gap-1.5">
              {PASS_DRIVERS.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDriver(d)}
                  className={cn(
                    'inline-flex items-center rounded-full border px-2.5 min-h-11 sm:min-h-7 text-xs transition-colors',
                    driver === d ? 'border-primary bg-accent text-accent-foreground font-semibold' : 'border-hairline bg-background text-foreground hover:border-primary/50',
                  )}
                >
                  {t(PASS_DRIVER_KEYS[d])}
                </button>
              ))}
            </div>
            <div className="flex gap-2">
              <Button size="sm" disabled={busy !== null} onClick={() => setStatus('pass')}>
                {busy === 'pass' && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {t('jobs.assessment.read.confirmPass')}
              </Button>
              <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => { setPassing(false); setDriver(null) }}>
                {t('common.cancel')}
              </Button>
            </div>
          </section>
        )}
      </CardContent>
    </Card>
  )
}
