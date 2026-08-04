import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight, FileText } from 'lucide-react'
import { api } from '../api'
import type { CoachSessionSummary } from '../types'
import { relativeTime } from '../lib/relativeTime'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { SectionCard } from '@/components/app/SectionCard'

/**
 * "Past sessions" panel for the /coach ready phase (P1 session history).
 * Before this existed, closed sessions — including every program
 * synthesis (offer decision, development plan, negotiation script,
 * role-fit read) — were write-once-read-never: the backend kept them,
 * but nothing surfaced the ids after close.
 *
 * Lists ALL contexts on purpose: the one-coach story means your offer
 * decision and your career coaching are the same advisor's history.
 * Supplemental UX like CoachMemoryCard — renders nothing on error or
 * when there is no history yet (a brand-new user's ready screen stays
 * clean).
 */

const LIST_LIMIT = 20

/** Explicit literal map so the typed t() accepts a dynamically-selected
 * key (codebase pattern — cf. SectionStrings in Help.tsx). Unknown
 * contexts (a future backend addition) fall back to the raw string. */
const CONTEXT_LABEL_KEYS = {
  coach: 'coachHistory.contexts.coach',
  career_base: 'coachHistory.contexts.career_base',
  offer_decision: 'coachHistory.contexts.offer_decision',
  promotion: 'coachHistory.contexts.promotion',
  negotiation: 'coachHistory.contexts.negotiation',
  role_fit: 'coachHistory.contexts.role_fit',
} as const

type KnownContext = keyof typeof CONTEXT_LABEL_KEYS

export default function CoachSessionHistory({ className }: { className?: string }) {
  const { t } = useTranslation()
  const [sessions, setSessions] = useState<CoachSessionSummary[] | null>(null)
  const [errored, setErrored] = useState(false)

  useEffect(() => {
    let cancelled = false
    api
      .get<CoachSessionSummary[]>(`/coach/sessions?status=closed&limit=${LIST_LIMIT}`)
      .then((rows) => {
        if (!cancelled) setSessions(rows)
      })
      .catch(() => {
        if (!cancelled) setErrored(true)
      })
    return () => {
      cancelled = true
    }
  }, [])

  if (errored) return null
  if (sessions === null) {
    return (
      <div className={className}>
        <Skeleton className="h-24 w-full rounded-lg" />
      </div>
    )
  }
  if (sessions.length === 0) return null

  return (
    <SectionCard title={t('coachHistory.title')} className={className}>
      <ul className="space-y-2">
        {sessions.map((s) => {
          const contextLabel =
            s.context in CONTEXT_LABEL_KEYS
              ? t(CONTEXT_LABEL_KEYS[s.context as KnownContext])
              : s.context
          return (
            <li key={s.id}>
              <Link
                to={`/coach/sessions/${s.id}`}
                className="group flex items-center justify-between gap-4 rounded-md border border-hairline bg-card px-4 py-3 hover:border-primary/40 transition-colors"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground truncate">
                    {s.title || t('careerCoach.untitledSession')}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {contextLabel} · {relativeTime(s.updated_at)}
                  </p>
                </div>
                <span className="flex shrink-0 items-center gap-2">
                  {s.has_synthesis && (
                    <Badge variant="secondary" className="gap-1 font-normal">
                      <FileText className="h-3 w-3" aria-hidden />
                      {t('coachHistory.synthesisBadge')}
                    </Badge>
                  )}
                  <ArrowRight
                    className="h-3.5 w-3.5 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100"
                    aria-hidden
                  />
                </span>
              </Link>
            </li>
          )
        })}
      </ul>
    </SectionCard>
  )
}
