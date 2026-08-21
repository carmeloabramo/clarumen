import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { streamCoachSynthesis } from '../lib/coachStream'
import SynthesisProgress, { type SynthesisPhase } from '../components/SynthesisProgress'
import { Job, SynthesisKind } from '../types'
import CoachChat from '../components/CoachChat'
import NegotiationSynthesisView, {
  type NegotiationSynthesis,
} from '../components/NegotiationSynthesisView'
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

/** Salary-negotiation coaching page (Bucket B B22). Reached from the
 * "Negotiate this offer" button on /jobs/{id} when the job is in
 * 'offer' status (?job={id}); falls back to auto-detecting the single
 * offer when no param is given.
 *
 * Shape:
 * - Top: read-only offer summary so the user knows which offer this
 *   conversation targets.
 * - Middle: synthesise button + status.
 * - Bottom: CoachChat with context='negotiation' OR
 *   NegotiationSynthesisView once synthesis lands.
 */
export default function NegotiationCoachView() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const jobParam = params.get('job')
  const [offer, setOffer] = useState<Job | null | undefined>(undefined)
  // Full offer list, kept so the unresolved states below can distinguish
  // "no offers at all" (not-ready guard) from "several offers, none picked"
  // (offer picker). Previously both collapsed to "No offer to negotiate
  // yet." — factually wrong for a user with two offers on the board.
  const [allOffers, setAllOffers] = useState<Job[]>([])
  const [session, setSession] = useState<CoachSession | null>(null)
  const [synthesizing, setSynthesizing] = useState(false)
  // Progress signals for the 90-250s synthesis call — see
  // components/SynthesisProgress.tsx for why a bare spinner was not enough.
  const [synthesisPhase, setSynthesisPhase] = useState<SynthesisPhase>('analysing')
  const [synthesisStartedAt, setSynthesisStartedAt] = useState(0)
  const [error, setError] = useState<string | null>(null)

  // Resolve the offer being negotiated: the ?job= param if it points at
  // an offer-status job, otherwise the single offer in play. Mirrors the
  // server-side gating in _strategy_context (single 'offer' job).
  useEffect(() => {
    api
      .get<Job[]>('/jobs?status=offer')
      .then((offers) => {
        setAllOffers(offers)
        // A negotiation is always about one specific offer. When a ?job=
        // param is present, resolve it strictly: if that job has left
        // 'offer' status it's gone, so null out — never fall through to
        // the single-offer auto-detect, which would silently substitute a
        // different offer's data. The auto-detect path applies only when
        // no param was given. With >=2 offers and no resolution, the
        // picker below lets the user choose explicitly.
        const picked = jobParam
          ? (offers.find((j) => j.id === jobParam) ?? null)
          : offers.length === 1
            ? offers[0]
            : null
        setOffer(picked)
      })
      .catch(() => setOffer(null))
  }, [jobParam])

  // Resume any open negotiation session OR rely on CoachChat to lazy-create.
  useEffect(() => {
    api
      .get<CoachSession>('/coach/sessions/current?context=negotiation')
      .then(setSession)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 404) return
        setError(e.message)
      })
  }, [])

  const synthesize = async () => {
    if (!session) {
      toast.error(t('negotiation.noSessionYet'))
      return
    }
    setSynthesizing(true)
    setSynthesisPhase('analysing')
    setSynthesisStartedAt(Date.now())
    setError(null)
    // 2026-06-01: synthesis now streams. See OfferDecisionView for pattern.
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
          // Fire the extractor for symmetry. No-op for negotiation sessions
          // (the API early-returns []), but keeps the pattern uniform.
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

  if (offer === undefined) {
    return (
      <PageContainer className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageContainer>
    )
  }

  if (offer === null) {
    // Several offers in play but none resolved (no ?job= param, or the
    // param's job left offer status): let the user pick which offer this
    // negotiation is about instead of claiming there's nothing to negotiate.
    if (allOffers.length >= 2) {
      return (
        <PageContainer size="sm" className="space-y-4">
          <Button variant="ghost" size="sm" onClick={() => nav('/board')} className="-ml-3">
            <ArrowLeft className="h-4 w-4" /> {t('negotiation.backToBoard')}
          </Button>
          <div>
            <h1 className="text-lg font-medium text-foreground">
              {t('negotiation.pickOfferTitle')}
            </h1>
            <p className="mt-1 text-sm text-muted-foreground">
              {t('negotiation.pickOfferBody', { count: allOffers.length })}
            </p>
          </div>
          <div className="space-y-2">
            {allOffers.map((j) => (
              <button
                key={j.id}
                type="button"
                onClick={() => nav(`/negotiate-salary?job=${j.id}`)}
                className="w-full text-left rounded-lg border border-hairline bg-card px-4 py-3 hover:border-primary transition-colors"
              >
                <p className="text-sm font-medium text-foreground">
                  {j.title || t('jobs.detail.untitled')}
                </p>
                <p className="text-xs text-muted-foreground">
                  {j.company} · {j.location}
                </p>
              </button>
            ))}
          </div>
        </PageContainer>
      )
    }
    return (
      <PageContainer size="sm" className="space-y-4">
        <Button variant="ghost" size="sm" onClick={() => nav('/board')} className="-ml-3">
          <ArrowLeft className="h-4 w-4" /> {t('negotiation.backToBoard')}
        </Button>
        <Alert>
          <AlertTitle>{t('negotiation.notReadyTitle')}</AlertTitle>
          <AlertDescription>{t('negotiation.notReadyBody')}</AlertDescription>
        </Alert>
        {/* P2 — a locked door now shows the map. */}
        <Button asChild variant="ghost" size="sm" className="-ml-3">
          <Link to="/programs">{t('programs.seeAll')}</Link>
        </Button>
      </PageContainer>
    )
  }

  const compRange =
    offer.comp_min !== null || offer.comp_max !== null
      ? `${offer.comp_min ?? '?'}–${offer.comp_max ?? '?'} ${offer.currency ?? ''}`.trim()
      : null

  const synthesisReady =
    session?.phase === 'synthesis' &&
    session.synthesis_kind === 'negotiation' &&
    session.synthesis !== null

  return (
    <PageContainer className="space-y-8">
      <PageHeader
        title={t('negotiation.title')}
        description={t('negotiation.subtitle')}
        breadcrumb={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => nav(`/jobs/${offer.id}`)}
            className="-ml-3 h-7 text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5 mr-1" /> {t('negotiation.backToJob')}
          </Button>
        }
        divider={false}
      />

      <section>
        <h2 className="text-sm font-medium text-muted-foreground mb-2">
          {t('negotiation.offerLabel')}
        </h2>
        <Card>
          <CardContent className="p-4 space-y-1">
            <p className="text-sm font-medium text-foreground">
              {offer.title || t('jobs.detail.untitled')}
            </p>
            <p className="text-xs text-muted-foreground">
              {offer.company} · {offer.location}
            </p>
            <p className="text-xs text-foreground pt-1">
              <span className="text-muted-foreground font-medium">
                {t('negotiation.compRangeLabel')}:
              </span>{' '}
              {compRange ?? t('negotiation.noCompRange')}
            </p>
          </CardContent>
        </Card>
      </section>

      {synthesisReady ? (
        <section>
          <h2 className="text-sm font-medium text-muted-foreground mb-2">
            {t('negotiation.synthesisHeader')}
          </h2>
          <NegotiationSynthesisView
            synthesis={session!.synthesis as NegotiationSynthesis}
          />
          <SessionHistoryLink sessionId={session!.id} className="mt-3" />
          <AiDisclosureFooter disclosureKey="coachChat.aiGeneratedNote" className="mt-4" />
        </section>
      ) : (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-muted-foreground">
              {t('negotiation.coachHeader')}
            </h2>
            <Button onClick={synthesize} disabled={synthesizing} size="sm">
              <Sparkles className="h-4 w-4" />
              {synthesizing ? t('common.generating') : t('negotiation.synthesizeCta')}
            </Button>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          {synthesizing && (
            <SynthesisProgress phase={synthesisPhase} startedAt={synthesisStartedAt} />
          )}
          <div className="border border-hairline rounded-lg overflow-hidden h-[60vh]">
            <CoachChat
              context="negotiation"
              openingHint={t('negotiation.coach.openingHint')}
              placeholder={t('negotiation.coach.placeholder')}
              onSessionChange={(id) => {
                if (id && id !== session?.id) {
                  api
                    .get<CoachSession>('/coach/sessions/current?context=negotiation')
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
