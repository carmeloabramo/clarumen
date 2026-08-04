import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import { JobDetail } from '../types'
import AiDisclosureFooter from './AiDisclosureFooter'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { Badge } from '@/components/ui/badge'

type Props = { job: JobDetail; onChange?: () => void }

type Feedback = {
  star_completeness?: string
  recruiter_readback?: string
  gaps?: string[]
  narrative?: string
  score?: number | null
}

type Turn = {
  idx: number
  question: string
  answer: string | null
  feedback: Feedback | null
  score: number | null
}

type Session = {
  id: string
  job_id: string | null
  status: 'open' | 'completed' | 'abandoned'
  current_question_idx: number
  total: number
  created_at: string
  completed_at: string | null
  turns: Turn[]
}

type StartResponse = {
  session_id: string
  total: number
  current_idx: number
  question: string
  status: string
}

type AnswerResponse = {
  feedback: Feedback
  score: number | null
  completed: boolean
  next_question: string | null
  current_idx: number
}

const SESSION_KEY_PREFIX = 'clarumen_mock_interview_session_for_job_'

export default function MockInterviewView({ job }: Props) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  const [answer, setAnswer] = useState('')

  // Restore the in-progress session from localStorage on mount so reloads
  // during an answer don't lose the user's place.
  useEffect(() => {
    const sid = window.localStorage.getItem(`${SESSION_KEY_PREFIX}${job.id}`)
    if (!sid) return
    api
      .get<Session>(`/mock-interview/${sid}`)
      .then((s) => setSession(s))
      .catch(() => {
        // Stale localStorage — clear and stay on the empty state.
        window.localStorage.removeItem(`${SESSION_KEY_PREFIX}${job.id}`)
      })
  }, [job.id])

  const startSession = async () => {
    setBusy(true)
    setError(null)
    try {
      const res = await api.post<StartResponse>(`/jobs/${job.id}/mock-interview/start`)
      // Fetch the freshly-created session to get the canonical Session shape.
      const fresh = await api.get<Session>(`/mock-interview/${res.session_id}`)
      setSession(fresh)
      window.localStorage.setItem(`${SESSION_KEY_PREFIX}${job.id}`, res.session_id)
    } catch (e) {
      if (e instanceof ApiError && e.status === 402) {
        setError(t('jobsMockInterview.upgradeRequired'))
      } else {
        setError((e as Error).message)
      }
    } finally {
      setBusy(false)
    }
  }

  const submitAnswer = async () => {
    if (!session || !answer.trim()) return
    setBusy(true)
    setError(null)
    try {
      const res = await api.post<AnswerResponse>(
        `/mock-interview/${session.id}/answer`,
        { answer: answer.trim() },
      )
      // Refetch the session so the turn list reflects the new answer + feedback.
      const fresh = await api.get<Session>(`/mock-interview/${session.id}`)
      setSession(fresh)
      setAnswer('')
      if (res.completed) {
        window.localStorage.removeItem(`${SESSION_KEY_PREFIX}${job.id}`)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const resetSession = () => {
    window.localStorage.removeItem(`${SESSION_KEY_PREFIX}${job.id}`)
    setSession(null)
    setAnswer('')
    setError(null)
  }

  // ─── Empty state ────────────────────────────────────────────────────
  // Art. 50 remediation: every state of this view renders the disclosure
  // footer. The mock interview is an interactive AI conversation (50(1))
  // and was the one interactive surface the original disclosure pass
  // missed — it also had no helpline, despite being the product's most
  // emotionally loaded interactive surface. Uses the mockInterview
  // disclosure variant: the coach line's "automated check" sentence would
  // be false here (the distress classifier runs on coach turns only).
  if (!session) {
    return (
      <>
        <Card className="border-hairline shadow-xs">
          <CardContent className="p-5 space-y-3">
            <h3 className="text-base font-medium text-foreground">
              {t('jobsMockInterview.title')}
            </h3>
            <p className="text-sm text-muted-foreground leading-relaxed">
              {t('jobsMockInterview.intro')}
            </p>
            {error && <p className="text-destructive text-sm">{error}</p>}
            <Button onClick={startSession} disabled={busy} size="sm">
              {busy ? t('common.generating') : t('jobsMockInterview.start')}
            </Button>
          </CardContent>
        </Card>
        <AiDisclosureFooter disclosureKey="jobsMockInterview.aiDisclosure" className="mt-4" />
      </>
    )
  }

  // ─── In-progress state ──────────────────────────────────────────────
  if (session.status === 'open') {
    const currentTurn = session.turns.find((tt) => tt.idx === session.current_question_idx)
    if (!currentTurn) {
      return <p className="text-destructive text-sm">{t('jobsMockInterview.errorNoTurn')}</p>
    }

    const answeredTurns = session.turns.filter((tt) => tt.answer !== null)

    return (
      <div className="space-y-4">
        {/* Previously answered turns, collapsed */}
        {answeredTurns.map((tt) => (
          <Card key={tt.idx} className="border-hairline shadow-xs opacity-90">
            <CardContent className="p-5 space-y-2">
              <div className="flex items-center justify-between gap-3">
                <Badge variant="secondary">
                  {t('jobsMockInterview.questionN', { n: tt.idx + 1, total: session.total })}
                </Badge>
                {tt.score !== null && (
                  <Badge variant="outline">{t('jobsMockInterview.scoreN', { n: tt.score })}/5</Badge>
                )}
              </div>
              <p className="text-sm font-medium text-foreground">{tt.question}</p>
              {tt.answer && (
                <details className="text-sm text-muted-foreground">
                  <summary className="cursor-pointer">{t('jobsMockInterview.yourAnswer')}</summary>
                  <p className="mt-2 whitespace-pre-wrap">{tt.answer}</p>
                </details>
              )}
            </CardContent>
          </Card>
        ))}

        {/* Current question */}
        <Card className="border-primary/30 bg-primary/5 shadow-xs">
          <CardContent className="p-5 space-y-3">
            <Badge>
              {t('jobsMockInterview.questionN', { n: currentTurn.idx + 1, total: session.total })}
            </Badge>
            <p className="text-[15px] font-medium text-foreground leading-relaxed">
              {currentTurn.question}
            </p>
            <Textarea
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              placeholder={t('jobsMockInterview.answerPlaceholder')}
              maxLength={8000}
              rows={8}
              className="resize-y"
              disabled={busy}
            />
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs text-muted-foreground tabular-nums">
                {answer.length} / 8000
              </span>
              <Button onClick={submitAnswer} disabled={busy || !answer.trim()} size="sm">
                {busy ? t('common.generating') : t('jobsMockInterview.submitAnswer')}
              </Button>
            </div>
            {error && <p className="text-destructive text-sm">{error}</p>}
          </CardContent>
        </Card>
        <AiDisclosureFooter disclosureKey="jobsMockInterview.aiDisclosure" />
      </div>
    )
  }

  // ─── Abandoned state ────────────────────────────────────────────────
  // The DB CHECK constraint allows 'abandoned' but no code path writes
  // it yet (start endpoint only sets 'open'; answer endpoint flips to
  // 'completed'). Guard explicitly so a future abandoned-marker doesn't
  // silently render as a confusing all-null completed view.
  if (session.status === 'abandoned') {
    return (
      <>
        <Card className="border-hairline shadow-xs">
        <CardContent className="p-5 space-y-3">
          <h3 className="text-base font-medium text-foreground">
            {t('jobsMockInterview.abandonedTitle')}
          </h3>
          <p className="text-sm text-muted-foreground">
            {t('jobsMockInterview.abandonedBody')}
          </p>
          <Button onClick={resetSession} size="sm">
            {t('jobsMockInterview.startAnother')}
          </Button>
        </CardContent>
      </Card>
        <AiDisclosureFooter disclosureKey="jobsMockInterview.aiDisclosure" className="mt-4" />
      </>
    )
  }

  // ─── Completed state ────────────────────────────────────────────────
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-base font-medium text-foreground">
          {t('jobsMockInterview.completedTitle')}
        </h3>
        <Button onClick={resetSession} variant="outline" size="sm">
          {t('jobsMockInterview.startAnother')}
        </Button>
      </div>
      {session.turns.map((tt) => (
        <Card key={tt.idx} className="border-hairline shadow-xs">
          <CardContent className="p-5 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <Badge variant="secondary">
                {t('jobsMockInterview.questionN', { n: tt.idx + 1, total: session.total })}
              </Badge>
              {tt.score !== null && (
                <Badge variant="outline">{t('jobsMockInterview.scoreN', { n: tt.score })}/5</Badge>
              )}
            </div>
            <p className="text-sm font-medium text-foreground">{tt.question}</p>
            {tt.answer && (
              <div>
                <p className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-1">
                  {t('jobsMockInterview.yourAnswer')}
                </p>
                <p className="text-sm whitespace-pre-wrap text-foreground/85">{tt.answer}</p>
              </div>
            )}
            {tt.feedback && (
              <div className="space-y-3 pt-2 border-t border-hairline">
                {tt.feedback.star_completeness && (
                  <div>
                    <p className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-1">
                      {t('jobsMockInterview.starCompleteness')}
                    </p>
                    <p className="text-sm text-foreground/85">{tt.feedback.star_completeness}</p>
                  </div>
                )}
                {tt.feedback.recruiter_readback && (
                  <div>
                    <p className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-1">
                      {t('jobsMockInterview.recruiterReadback')}
                    </p>
                    <p className="text-sm text-foreground/85 italic">
                      “{tt.feedback.recruiter_readback}”
                    </p>
                  </div>
                )}
                {tt.feedback.gaps && tt.feedback.gaps.length > 0 && (
                  <div>
                    <p className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-1">
                      {t('jobsMockInterview.gaps')}
                    </p>
                    <ul className="text-sm text-foreground/85 list-disc pl-5 space-y-1">
                      {tt.feedback.gaps.map((g, i) => (
                        <li key={i}>{g}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {tt.feedback.narrative && (
                  <div>
                    <p className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-1">
                      {t('jobsMockInterview.tightenedReframe')}
                    </p>
                    <p className="text-sm text-foreground/85 whitespace-pre-wrap">
                      {tt.feedback.narrative}
                    </p>
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      ))}
      <AiDisclosureFooter disclosureKey="jobsMockInterview.aiDisclosure" />
    </div>
  )
}
