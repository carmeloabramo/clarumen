import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { coachApi, jobsApi } from '../../api'
import type { JobStatus } from '../../types'
import OutcomeChips from '../jobs/OutcomeChips'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'

/**
 * Open loops (plan Step 1, 2026-09-06): the two things the user can close
 * in one tap, between the hero and the progress strip. Hidden when both
 * lists are empty; a new user sees nothing here in week one.
 *
 * Commitments: the coach's own next-session question ("last time you said
 * you'd …") asked one screen earlier — answering it means the coach won't.
 * Pending outcomes: closed/offer roles with no reason yet (30 days, max 5).
 */
export type OpenCommitment = {
  id: string
  next_step: string
  due: string | null
  context: string
  created_at: string | null
}

export type PendingOutcome = {
  id: string
  title: string
  company: string
  status: JobStatus
  prev_status: JobStatus | null
  since: string | null
}

export type NextStepKind = 'interview_prep' | 'follow_up' | 'decide'

/** Rule-based actions from the board (backend services/next_steps.py). */
export type NextStep = {
  job_id: string
  kind: NextStepKind
  title: string
  company: string
  days: number
}

type Props = {
  commitments: OpenCommitment[]
  outcomes: PendingOutcome[]
  nextSteps?: NextStep[]
}

export default function OpenLoops({ commitments, outcomes, nextSteps = [] }: Props) {
  const { t } = useTranslation()
  const [doneCommitments, setDoneCommitments] = useState<Set<string>>(new Set())
  const [doneOutcomes, setDoneOutcomes] = useState<Set<string>>(new Set())
  const liveCommitments = commitments.filter((c) => !doneCommitments.has(c.id))
  const liveOutcomes = outcomes.filter((o) => !doneOutcomes.has(o.id))
  const [doneSteps, setDoneSteps] = useState<Set<string>>(new Set())
  const liveSteps = nextSteps.filter((s) => !doneSteps.has(s.job_id))
  if (liveCommitments.length === 0 && liveOutcomes.length === 0 && liveSteps.length === 0) return null

  return (
    <section aria-labelledby="open-loops-heading">
      <header className="mb-4">
        <h2 id="open-loops-heading" className="t-section text-foreground">{t('home.openLoops.title')}</h2>
      </header>
      <div className="space-y-3">
        {liveSteps.map((s) => (
          <NextStepRow key={s.job_id} step={s} onDone={() => setDoneSteps((d) => new Set(d).add(s.job_id))} />
        ))}
        {liveCommitments.map((c) => (
          <CommitmentRow key={c.id} commitment={c} onDone={() => setDoneCommitments((s) => new Set(s).add(c.id))} />
        ))}
        {liveOutcomes.map((o) => (
          <Card key={o.id} className="shadow-xs border-0">
            <CardContent className="p-4">
              <p className="text-sm text-foreground">
                <Link to={`/jobs/${o.id}`} className="font-medium hover:text-primary hover:underline underline-offset-2">
                  {o.title || t('jobs.board.untitled')}
                </Link>
                {o.company && <span className="text-muted-foreground"> · {o.company}</span>}
                <span className="text-muted-foreground"> · {t(o.status === 'offer' ? 'home.openLoops.reachedOffer' : 'home.openLoops.closed')}</span>
              </p>
              <OutcomeChips
                className="mt-3"
                jobId={o.id}
                status={o.status}
                prevStatus={o.prev_status}
                noSkip
                onRecorded={() => setDoneOutcomes((s) => new Set(s).add(o.id))}
              />
            </CardContent>
          </Card>
        ))}
        {liveOutcomes.length > 0 && (
          <p className="text-[13px]">
            <Link to="/board?view=closed" className="text-foreground/80 underline underline-offset-2 decoration-muted-foreground/40 hover:text-primary hover:decoration-primary transition-colors">
              {t('home.openLoops.allClosed')} <span aria-hidden>→</span>
            </Link>
          </p>
        )}
      </div>
    </section>
  )
}

function CommitmentRow({ commitment, onDone }: { commitment: OpenCommitment; onDone: () => void }) {
  const { t } = useTranslation()
  const [kind, setKind] = useState<'done' | 'partial' | 'dropped' | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (k: 'done' | 'partial' | 'dropped', text: string) => {
    setBusy(true)
    try {
      await coachApi.reviewCommitment(commitment.id, { kind: k, note: text.trim() || null })
      onDone()
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className="shadow-xs border-0">
      <CardContent className="p-4">
        <p className="eyebrow mb-1.5">{t('home.openLoops.commitmentEyebrow')}</p>
        <p className="text-sm text-foreground">
          {t('home.openLoops.lastTime')} <span className="font-medium">{t('home.openLoops.quote', { text: commitment.next_step })}</span>
          {commitment.due && <span className="text-muted-foreground"> ({commitment.due})</span>}
        </p>
        {kind === null ? (
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => submit('done', '')}>{t('home.openLoops.done')}</Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => setKind('partial')}>{t('home.openLoops.partly')}</Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => submit('dropped', '')}>{t('home.openLoops.dropped')}</Button>
          </div>
        ) : (
          <div className="mt-3 space-y-2">
            <Textarea
              value={note}
              onChange={(e) => setNote(e.target.value.slice(0, 200))}
              rows={2}
              placeholder={t('home.openLoops.notePlaceholder')}
              className="text-sm"
            />
            <div className="flex gap-2">
              <Button size="sm" disabled={busy} onClick={() => submit(kind, note)}>{t('home.openLoops.save')}</Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => setKind(null)}>{t('common.cancel')}</Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

const STEP_TAB: Record<NextStepKind, string> = {
  interview_prep: '?tab=prep',
  follow_up: '',
  decide: '',
}

function NextStepRow({ step, onDone }: { step: NextStep; onDone: () => void }) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const role = step.title || t('jobs.board.untitled')
  const snooze = async () => {
    setBusy(true)
    try {
      await jobsApi.snoozeNextStep(step.job_id, step.kind)
      onDone()
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card className="shadow-xs border-0">
      <CardContent className="p-4">
        <p className="eyebrow mb-1.5">{t('home.openLoops.nextStepEyebrow')}</p>
        <p className="text-sm text-foreground">
          {t(`home.openLoops.nextStep.${step.kind}`, { role, company: step.company || role, days: step.days })}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" asChild>
            <Link to={`/jobs/${step.job_id}${STEP_TAB[step.kind]}`}>{t(`home.openLoops.nextStepAction.${step.kind}`)}</Link>
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={snooze}>{t('home.openLoops.notNow')}</Button>
        </div>
      </CardContent>
    </Card>
  )
}
