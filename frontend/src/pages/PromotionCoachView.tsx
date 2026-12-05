import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { streamCoachSynthesis } from '../lib/coachStream'
import SynthesisProgress, { type SynthesisPhase } from '../components/SynthesisProgress'
import CoachChat from '../components/CoachChat'
import CurrentRoleSummary from '../components/CurrentRoleSummary'
import DevelopmentPlanView, { type DevelopmentPlan } from '../components/DevelopmentPlanView'
import { Role } from '../components/RoleEditModal'
import AiDisclosureFooter from '../components/AiDisclosureFooter'
import SessionHistoryLink from '../components/SessionHistoryLink'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import type { SynthesisKind } from '../types'

type CoachSession = {
  id: string
  phase: 'chat' | 'synthesis'
  messages: Array<{ role: 'user' | 'assistant'; content: string }>
  synthesis: unknown
  synthesis_kind: SynthesisKind | null
  context: string
  status: string
}

/** Promotion / growth-in-place coaching page. Reached from the
 * `/career-base` nudge card next to the user's current role.
 *
 * Shape:
 * - Top: read-only CurrentRoleSummary so the user knows which role
 *   this conversation targets.
 * - Middle: synthesise button + status.
 * - Bottom: CoachChat with context='promotion' OR DevelopmentPlanView
 *   once synthesis lands.
 */
export default function PromotionCoachView() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [currentRole, setCurrentRole] = useState<Role | null | undefined>(undefined)
  const [session, setSession] = useState<CoachSession | null>(null)
  const [synthesizing, setSynthesizing] = useState(false)
  // Progress signals for the 90-250s synthesis call — see
  // components/SynthesisProgress.tsx for why a bare spinner was not enough.
  const [synthesisPhase, setSynthesisPhase] = useState<SynthesisPhase>('analysing')
  const [synthesisStartedAt, setSynthesisStartedAt] = useState(0)
  const [error, setError] = useState<string | null>(null)

  // Fetch the user's roles, pick the one with end_date===null. Mirrors
  // the server-side query inside _strategy_context for symmetry.
  useEffect(() => {
    api
      .get<Role[]>('/career-base/roles')
      .then((roles) => {
        const current = roles.find((r) => r.end_date === null && r.start_date !== null) ?? null
        setCurrentRole(current)
      })
      .catch(() => setCurrentRole(null))
  }, [])

  // Resume any open promotion session OR rely on CoachChat to lazy-create.
  useEffect(() => {
    api
      .get<CoachSession>('/coach/sessions/current?context=promotion')
      .then(setSession)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 404) return
        setError(e.message)
      })
  }, [])

  const synthesize = async () => {
    if (!session) {
      toast.error(t('promotion.noSessionYet'))
      return
    }
    setSynthesizing(true)
    setSynthesisPhase('analysing')
    setSynthesisStartedAt(Date.now())
    setError(null)
    // 2026-06-01: synthesis now streams to keep the proxy alive during the
    // long Opus call. See OfferDecisionView for the pattern + rationale.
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
          // Fire the extractor so any achievement / role-bullet / positioning
          // proposals from the conversation surface in CoachProposalsReview
          // on /career-base + /strategy. No-op if the conversation didn't
          // produce extractable proposals (the extractor returns []).
          // Surface a soft toast on failure — the development plan itself
          // succeeded, so don't alarm the user, but flag that the
          // proposal-surfacing path didn't run.
          api
            .post(`/coach/sessions/${session.id}/extract`, {})
            .catch(() => toast.info(t('promotion.extractFailedNote')))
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

  if (currentRole === undefined) {
    return (
      <PageContainer className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageContainer>
    )
  }

  if (currentRole === null) {
    return (
      <PageContainer size="sm" className="space-y-4">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => nav('/career-base')}
          className="-ml-3"
        >
          <ArrowLeft className="h-4 w-4" /> {t('promotion.backToCareerBase')}
        </Button>
        <Alert>
          <AlertTitle>{t('promotion.noCurrentRoleTitle')}</AlertTitle>
          {/*
            AlertDescription wraps a Button-as-Link here intentionally.
            shadcn's AlertDescription renders as a div, and the routing
            CTA reads more naturally inside the description block than
            as a separate region. Other Alerts in the codebase put the
            button outside; this one is a single clear call-to-action
            on a routing notice (no surrounding controls), so the
            in-description placement is the deliberate exception.
          */}
          <AlertDescription className="space-y-2">
            <p>{t('promotion.noCurrentRoleBody')}</p>
            <Button asChild size="sm">
              <Link to="/career-base">{t('promotion.addCurrentRoleCta')}</Link>
            </Button>
          </AlertDescription>
        </Alert>
        {/* P2 — a locked door now shows the map: every not-ready guard
            links to the standing programs index. */}
        <Button asChild variant="ghost" size="sm" className="-ml-3">
          <Link to="/programs">{t('programs.seeAll')}</Link>
        </Button>
      </PageContainer>
    )
  }

  const synthesisReady =
    session?.phase === 'synthesis' &&
    session.synthesis_kind === 'promotion' &&
    session.synthesis !== null

  return (
    <PageContainer className="space-y-8">
      <PageHeader
        title={t('promotion.title')}
        description={t('promotion.subtitle')}
        breadcrumb={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => nav('/career-base')}
            className="-ml-3 h-7 text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5 mr-1" /> {t('promotion.backToCareerBase')}
          </Button>
        }
        divider={false}
      />

      <section>
        <h2 className="text-sm font-medium text-muted-foreground mb-2">
          {t('promotion.currentRole')}
        </h2>
        <CurrentRoleSummary role={currentRole} />
      </section>

      {synthesisReady ? (
        <section>
          <h2 className="text-sm font-medium text-muted-foreground mb-2">
            {t('promotion.synthesisHeader')}
          </h2>
          <DevelopmentPlanView plan={session!.synthesis as DevelopmentPlan} />
          <SessionHistoryLink sessionId={session!.id} className="mt-3" />
          <AiDisclosureFooter disclosureKey="coachChat.aiGeneratedNote" className="mt-4" />
        </section>
      ) : (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-muted-foreground">
              {t('promotion.coachHeader')}
            </h2>
            <Button onClick={synthesize} disabled={synthesizing} size="sm">
              <Sparkles className="h-4 w-4" />
              {synthesizing ? t('common.generating') : t('promotion.synthesizeCta')}
            </Button>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          {synthesizing && (
            <SynthesisProgress phase={synthesisPhase} startedAt={synthesisStartedAt} />
          )}
          <div className="border border-hairline rounded-lg overflow-hidden h-[60vh]">
            <CoachChat
              context="promotion"
              openingHint={t('promotion.coach.openingHint')}
              placeholder={t('promotion.coach.placeholder')}
              onSessionChange={(id) => {
                if (id && id !== session?.id) {
                  api
                    .get<CoachSession>('/coach/sessions/current?context=promotion')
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
