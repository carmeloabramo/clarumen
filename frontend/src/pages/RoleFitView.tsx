import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { streamCoachSynthesis } from '../lib/coachStream'
import SynthesisProgress, { type SynthesisPhase } from '../components/SynthesisProgress'
import { SynthesisKind } from '../types'
import CoachChat from '../components/CoachChat'
import RoleFitSynthesisView, {
  type RoleFitSynthesis,
} from '../components/RoleFitSynthesisView'
import AiDisclosureFooter from '../components/AiDisclosureFooter'
import SessionHistoryLink from '../components/SessionHistoryLink'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'

type CoachSession = {
  id: string
  phase: 'chat' | 'synthesis'
  messages: Array<{ role: 'user' | 'assistant'; content: string }>
  synthesis: unknown
  synthesis_kind: SynthesisKind | null
  context: string
  status: string
}

/** Role-fit situational coaching page.
 *
 * Reached from the Assessment tab on a tracked job via the
 * "Discuss this role with your coach" button. Router state carries
 * the pre-created session id so we load it immediately rather than
 * waiting for the current-session poll to round-trip.
 *
 * Shape:
 * - Top: compact role context card (from router state).
 * - Middle: synthesise button + status.
 * - Bottom: CoachChat context='role_fit' OR RoleFitSynthesisView once
 *   synthesis lands.
 */
export default function RoleFitView() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const location = useLocation()

  // Router state passed by AssessmentView button:
  // { sessionId: string, jobId: string, roleLabel: string, recommendation: string }
  const routerState = (location.state as {
    sessionId?: string
    jobId?: string
    roleLabel?: string
    recommendation?: string
  } | null) ?? {}

  const [session, setSession] = useState<CoachSession | null>(null)
  const [sessionLoaded, setSessionLoaded] = useState(false)
  const [synthesizing, setSynthesizing] = useState(false)
  // Progress signals for the 90-250s synthesis call — see
  // components/SynthesisProgress.tsx for why a bare spinner was not enough.
  const [synthesisPhase, setSynthesisPhase] = useState<SynthesisPhase>('analysing')
  const [synthesisStartedAt, setSynthesisStartedAt] = useState(0)
  const [error, setError] = useState<string | null>(null)

  // On mount: if router state carries a session id, fetch that session
  // directly. Otherwise fall back to GET /coach/sessions/current?context=role_fit
  // (resumes an open session from a previous visit).
  useEffect(() => {
    const sessionId = routerState.sessionId

    const loadById = (id: string) =>
      api
        .get<CoachSession>(`/coach/sessions/${id}`)
        .then((s) => {
          setSession(s)
          setSessionLoaded(true)
        })
        .catch((e) => {
          if (e instanceof ApiError && e.status === 404) {
            // Session doesn't exist — fall through to current-session lookup.
            fallbackToCurrent()
          } else {
            setError(e.message)
            setSessionLoaded(true)
          }
        })

    const fallbackToCurrent = () =>
      api
        .get<CoachSession>('/coach/sessions/current?context=role_fit')
        .then((s) => {
          setSession(s)
          setSessionLoaded(true)
        })
        .catch((e) => {
          if (e instanceof ApiError && e.status === 404) {
            setSessionLoaded(true)
            return
          }
          setError(e.message)
          setSessionLoaded(true)
        })

    if (sessionId) {
      loadById(sessionId)
    } else {
      fallbackToCurrent()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const synthesize = async () => {
    if (!session) {
      toast.error(t('roleFit.noSessionYet'))
      return
    }
    setSynthesizing(true)
    setSynthesisPhase('analysing')
    setSynthesisStartedAt(Date.now())
    setError(null)
    const controller = new AbortController()
    try {
      for await (const ev of streamCoachSynthesis<CoachSession>(
        session.id,
        controller.signal,
      )) {
        if (ev.kind === 'delta') {
          // Content still discarded — synthesis output is JSON, not prose. But
          // ARRIVAL means the model stopped thinking and started writing, which
          // is the one progress signal available. React bails on an identical
          // value, so this re-renders once.
          setSynthesisPhase('drafting')
        } else if (ev.kind === 'done') {
          setSession(ev.session)
          api.post(`/coach/sessions/${session.id}/extract`, {}).catch(() => null)
        } else if (ev.kind === 'error') {
          setError(ev.message)
          break
        }
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('common.error'))
    } finally {
      setSynthesizing(false)
    }
  }

  if (!sessionLoaded) {
    return (
      <PageContainer className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageContainer>
    )
  }

  // Direct navigation with no context: no pre-seeded session in router state
  // and no open role_fit session to resume. Previously this rendered a blank
  // chat with a synthesise button that could only error — the one surface in
  // the app reachable by URL yet unusable and unexplained on arrival.
  if (!session && !routerState.sessionId && !routerState.jobId) {
    return (
      <PageContainer size="sm" className="space-y-4">
        <Button variant="ghost" size="sm" onClick={() => nav('/board')} className="-ml-3">
          <ArrowLeft className="h-4 w-4" /> {t('roleFit.backToBoard')}
        </Button>
        <Alert>
          <AlertTitle>{t('roleFit.notReadyTitle')}</AlertTitle>
          <AlertDescription>{t('roleFit.notReadyBody')}</AlertDescription>
        </Alert>
        {/* P2 — a locked door now shows the map. */}
        <Button asChild variant="ghost" size="sm" className="-ml-3">
          <Link to="/programs">{t('programs.seeAll')}</Link>
        </Button>
      </PageContainer>
    )
  }

  const synthesisReady =
    session?.phase === 'synthesis' &&
    session.synthesis_kind === 'role_fit' &&
    session.synthesis !== null

  const backHref = routerState.jobId ? `/jobs/${routerState.jobId}?tab=assessment` : '/board'
  const backLabel = routerState.jobId ? t('roleFit.backToJob') : t('roleFit.backToBoard')

  return (
    <PageContainer className="space-y-8">
      <PageHeader
        title={t('roleFit.title')}
        description={t('roleFit.subtitle')}
        breadcrumb={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => nav(backHref)}
            className="-ml-3 h-7 text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5 mr-1" /> {backLabel}
          </Button>
        }
        divider={false}
      />

      {/* Compact context card */}
      {(routerState.roleLabel || routerState.recommendation) && (
        <section>
          <h2 className="text-sm font-medium text-muted-foreground mb-2">
            {t('roleFit.roleUnderDiscussion')}
          </h2>
          <Card>
            <CardContent className="p-4 space-y-1">
              {routerState.roleLabel && (
                <p className="text-sm font-medium text-foreground">{routerState.roleLabel}</p>
              )}
              {routerState.recommendation && (
                <p className="text-xs text-muted-foreground">
                  {t('roleFit.assessorRecommendation')}:{' '}
                  <span className="font-medium text-foreground capitalize">
                    {routerState.recommendation}
                  </span>
                </p>
              )}
            </CardContent>
          </Card>
        </section>
      )}

      {synthesisReady ? (
        <section>
          <h2 className="text-sm font-medium text-muted-foreground mb-2">
            {t('roleFit.synthesisHeader')}
          </h2>
          <RoleFitSynthesisView synthesis={session!.synthesis as RoleFitSynthesis} />
          {routerState.jobId && (
            <div className="mt-3">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => nav(`/jobs/${routerState.jobId}?tab=assessment`)}
              >
                {t('roleFit.backToJob')}
              </Button>
            </div>
          )}
          <SessionHistoryLink sessionId={session!.id} className="mt-3" />
          <AiDisclosureFooter disclosureKey="coachChat.aiGeneratedNote" className="mt-4" />
        </section>
      ) : (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-muted-foreground">
              {t('roleFit.coachHeader')}
            </h2>
            <Button onClick={synthesize} disabled={synthesizing} size="sm">
              <Sparkles className="h-4 w-4" />
              {synthesizing ? t('common.generating') : t('roleFit.synthesizeCta')}
            </Button>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          {synthesizing && (
            <SynthesisProgress phase={synthesisPhase} startedAt={synthesisStartedAt} />
          )}
          <div className="border border-hairline rounded-lg overflow-hidden h-[60vh]">
            {/* initialSessionId hands off the pre-seeded session created by
                AssessmentView so CoachChat adopts it directly instead of
                polling GET /current (which could race or create a second empty
                session, orphaning the focus_notes seed). When no sessionId is
                in router state (e.g. direct navigation to /role-fit), the prop
                is undefined and CoachChat falls back to the current-poll path. */}
            <CoachChat
              context="role_fit"
              initialSessionId={routerState.sessionId}
              openingHint={t('roleFit.coach.openingHint')}
              placeholder={t('roleFit.coach.placeholder')}
              onSessionChange={(id) => {
                // Keep the parent session state in sync for the synthesize()
                // call. When initialSessionId was supplied the session is
                // already loaded on mount; this fires once with the same id —
                // a no-op thanks to the id guard. For the fallback (no router
                // state, lazy-create on first send) we fetch the newly created
                // session so synthesize() has its id.
                if (id && id !== session?.id) {
                  api
                    .get<CoachSession>(`/coach/sessions/${id}`)
                    .then(setSession)
                    .catch(() => null)
                }
              }}
            />
          </div>
        </section>
      )}
    </PageContainer>
  )
}
