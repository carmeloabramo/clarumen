import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { Job } from '../types'
import CoachChat from '../components/CoachChat'
import OfferComparisonTable from '../components/OfferComparisonTable'
import OfferDecisionSynthesisView, {
  type OfferDecisionSynthesis,
} from '../components/OfferDecisionSynthesisView'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'

type CoachSession = {
  id: string
  phase: 'chat' | 'synthesis'
  messages: Array<{ role: 'user' | 'assistant'; content: string }>
  synthesis: unknown
  synthesis_kind: string | null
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
    setError(null)
    try {
      const next = await api.post<CoachSession>(
        `/coach/sessions/${session.id}/synthesize`,
        {},
      )
      setSession(next)
      // Fire the extractor for symmetry with PromotionCoachView. No-op
      // for offer_decision sessions (the API early-returns []), but
      // keeps the synthesise → extract pattern uniform across both
      // dedicated coach pages.
      api.post(`/coach/sessions/${session.id}/extract`, {}).catch(() => null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('common.error'))
    } finally {
      setSynthesizing(false)
    }
  }

  if (offers === null) {
    return (
      <div className="p-6 max-w-5xl mx-auto space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  if (offers.length < 2) {
    return (
      <div className="p-6 max-w-3xl mx-auto space-y-4">
        <Button variant="ghost" size="sm" onClick={() => nav('/board')} className="-ml-3">
          <ArrowLeft className="h-4 w-4" /> {t('offerDecision.backToBoard')}
        </Button>
        <Alert>
          <AlertTitle>{t('offerDecision.notReadyTitle')}</AlertTitle>
          <AlertDescription>{t('offerDecision.notReadyBody')}</AlertDescription>
        </Alert>
      </div>
    )
  }

  const synthesisReady =
    session?.phase === 'synthesis' &&
    session.synthesis_kind === 'offer_decision' &&
    session.synthesis !== null

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => nav('/board')}
            className="-ml-3 mb-2 text-muted-foreground"
          >
            <ArrowLeft className="h-4 w-4" /> {t('offerDecision.backToBoard')}
          </Button>
          <h1 className="text-2xl font-semibold text-foreground">
            {t('offerDecision.title')}
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            {t('offerDecision.subtitle', { count: offers.length })}
          </p>
        </div>
      </div>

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
          <div className="border border-border rounded-lg overflow-hidden h-[60vh]">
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
    </div>
  )
}
