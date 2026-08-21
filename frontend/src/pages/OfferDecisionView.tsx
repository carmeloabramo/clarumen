import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { streamCoachSynthesis } from '../lib/coachStream'
import SynthesisProgress, { type SynthesisPhase } from '../components/SynthesisProgress'
import { Job, SynthesisKind } from '../types'
import CoachChat from '../components/CoachChat'
import OfferComparisonTable from '../components/OfferComparisonTable'
import AiDisclosureFooter from '../components/AiDisclosureFooter'
import SessionHistoryLink from '../components/SessionHistoryLink'
import OfferDecisionSynthesisView, {
  type OfferDecisionSynthesis,
} from '../components/OfferDecisionSynthesisView'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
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

/** Multi-offer decision support page. Reached from the kanban-board
 * banner that triggers when the user has >=2 jobs in 'offer' status.
 *
 * Shape:
 * - Top: read-only OfferComparisonTable (the "what am I comparing")
 * - Middle: synthesise button + status
 * - Bottom: CoachChat with context='offer_decision' OR
 *   OfferDecisionSynthesisView once synthesis lands
 */
export default function OfferDecisionView() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [offers, setOffers] = useState<Job[] | null>(null)
  const [session, setSession] = useState<CoachSession | null>(null)
  const [synthesizing, setSynthesizing] = useState(false)
  // Progress signals for the 90-250s synthesis call — see
  // components/SynthesisProgress.tsx for why a bare spinner was not enough.
  const [synthesisPhase, setSynthesisPhase] = useState<SynthesisPhase>('analysing')
  const [synthesisStartedAt, setSynthesisStartedAt] = useState(0)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .get<Job[]>('/jobs?status=offer')
      .then(setOffers)
      .catch(() => setOffers([]))
  }, [])

  // Resume any open offer_decision session OR rely on CoachChat to
  // lazy-create one on first send. Polling on mount keeps it cheap.
  useEffect(() => {
    api
      .get<CoachSession>('/coach/sessions/current?context=offer_decision')
      .then(setSession)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 404) return
        setError(e.message)
      })
  }, [])

  const synthesize = async () => {
    if (!session) {
      toast.error(t('offerDecision.noSessionYet'))
      return
    }
    setSynthesizing(true)
    setSynthesisPhase('analysing')
    setSynthesisStartedAt(Date.now())
    setError(null)
    // 2026-06-01: synthesis is now streamed (Phase 3 streaming ship) to
    // keep the proxy connection alive during the 90-250s Opus call.
    // `delta` events carry partial JSON which we discard — only the
    // final `done` event has the persisted session payload we display.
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
          // Fire the extractor for symmetry with PromotionCoachView. No-op
          // for offer_decision sessions (the API early-returns []), but
          // keeps the synthesise → extract pattern uniform.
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

  if (offers === null) {
    return (
      <PageContainer className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageContainer>
    )
  }

  if (offers.length < 2) {
    return (
      <PageContainer size="sm" className="space-y-4">
        <Button variant="ghost" size="sm" onClick={() => nav('/board')} className="-ml-3">
          <ArrowLeft className="h-4 w-4" /> {t('offerDecision.backToBoard')}
        </Button>
        <Alert>
          <AlertTitle>{t('offerDecision.notReadyTitle')}</AlertTitle>
          <AlertDescription>{t('offerDecision.notReadyBody')}</AlertDescription>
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
    session.synthesis_kind === 'offer_decision' &&
    session.synthesis !== null

  return (
    <PageContainer className="space-y-8">
      <PageHeader
        title={t('offerDecision.title')}
        description={t('offerDecision.subtitle', { count: offers.length })}
        breadcrumb={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => nav('/board')}
            className="-ml-3 h-7 text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5 mr-1" /> {t('offerDecision.backToBoard')}
          </Button>
        }
        divider={false}
      />

      <section>
        <h2 className="text-sm font-medium text-muted-foreground mb-2">
          {t('offerDecision.comparing')}
        </h2>
        <OfferComparisonTable offers={offers} />
      </section>

      {synthesisReady ? (
        <section>
          <h2 className="text-sm font-medium text-muted-foreground mb-2">
            {t('offerDecision.synthesisHeader')}
          </h2>
          <OfferDecisionSynthesisView
            synthesis={session!.synthesis as OfferDecisionSynthesis}
            offers={offers}
          />
          <div className="mt-3">
            <Button asChild variant="ghost" size="sm">
              <Link to="/board">{t('offerDecision.recordYourChoice')}</Link>
            </Button>
          </div>
          <SessionHistoryLink sessionId={session!.id} className="mt-3" />
          {/* Art. 50 — CoachChat unmounts in this state and takes its
              disclosure with it; the AI's output needs its own. */}
          <AiDisclosureFooter disclosureKey="coachChat.aiGeneratedNote" className="mt-4" />
        </section>
      ) : (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-muted-foreground">
              {t('offerDecision.coachHeader')}
            </h2>
            <Button onClick={synthesize} disabled={synthesizing} size="sm">
              <Sparkles className="h-4 w-4" />
              {synthesizing ? t('common.generating') : t('offerDecision.synthesizeCta')}
            </Button>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          {synthesizing && (
            <SynthesisProgress phase={synthesisPhase} startedAt={synthesisStartedAt} />
          )}
          <div className="border border-hairline rounded-lg overflow-hidden h-[60vh]">
            <CoachChat
              context="offer_decision"
              openingHint={t('offerDecision.coach.openingHint')}
              placeholder={t('offerDecision.coach.placeholder')}
              onSessionChange={(id) => {
                if (id && id !== session?.id) {
                  // Refetch session metadata so synthesizing has a session_id ready.
                  api
                    .get<CoachSession>('/coach/sessions/current?context=offer_decision')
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
