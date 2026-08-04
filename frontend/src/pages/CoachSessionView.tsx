import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, Check, ChevronDown, Pencil, X } from 'lucide-react'
import { api, ApiError } from '../api'
import type { Job, SynthesisKind } from '../types'
import CoachMessageList, { type CoachChatMessage } from '../components/CoachMessageList'
import DevelopmentPlanView, { type DevelopmentPlan } from '../components/DevelopmentPlanView'
import MarkdownView from '../components/MarkdownView'
import NegotiationSynthesisView, {
  type NegotiationSynthesis,
} from '../components/NegotiationSynthesisView'
import OfferDecisionSynthesisView, {
  type OfferDecisionSynthesis,
} from '../components/OfferDecisionSynthesisView'
import RoleFitSynthesisView, { type RoleFitSynthesis } from '../components/RoleFitSynthesisView'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState } from '@/components/app/EmptyState'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { cn } from '@/lib/utils'
import { useSurfaceView } from '../hooks/useSurfaceView'
import AiDisclosureFooter from '../components/AiDisclosureFooter'

/**
 * Read-only view of a single (typically closed) coach session — the
 * missing half of P1 session history. GET /sessions/{id} always served
 * closed sessions with full transcript + synthesis; this page finally
 * gives those ids a home. Rename works here too (the PATCH endpoint
 * explicitly allows closed sessions). No composer, no synthesis
 * controls — a still-open session gets a banner linking to its live
 * surface instead.
 */

type SessionFull = {
  id: string
  phase: string
  focus_notes: string
  messages: CoachChatMessage[]
  synthesis: unknown
  synthesis_kind: SynthesisKind | null
  status: string
  context: string
  title: string | null
  created_at: string
  updated_at: string
}

/** Where each context's LIVE surface lives — used by the open-session
 * banner. Mirrors the route table in App.tsx. */
const LIVE_ROUTE_BY_CONTEXT: Record<string, string> = {
  coach: '/coach',
  career_base: '/career-base',
  offer_decision: '/decide-offer',
  promotion: '/grow-here',
  negotiation: '/negotiate-salary',
  role_fit: '/role-fit',
}

/** Typed-t() literal map — same pattern as CoachSessionHistory. */
const CONTEXT_LABEL_KEYS = {
  coach: 'coachHistory.contexts.coach',
  career_base: 'coachHistory.contexts.career_base',
  offer_decision: 'coachHistory.contexts.offer_decision',
  promotion: 'coachHistory.contexts.promotion',
  negotiation: 'coachHistory.contexts.negotiation',
  role_fit: 'coachHistory.contexts.role_fit',
} as const

type KnownContext = keyof typeof CONTEXT_LABEL_KEYS

type DirectionsSynthesis = {
  directions: Array<{ slot: string; title: string; rationale: string; cv_md: string }>
  achievements_md: string
  positioning_md: string
}

export default function CoachSessionView() {
  const { t } = useTranslation()
  useSurfaceView('coach_session_view')
  const nav = useNavigate()
  const { id } = useParams<{ id: string }>()
  const [session, setSession] = useState<SessionFull | null>(null)
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'notfound' | 'error'>('loading')
  // Offer-decision syntheses reference jobs by id; the label map degrades
  // to a truncated id inside OfferDecisionSynthesisView when a job was
  // deleted since.
  const [jobs, setJobs] = useState<Job[]>([])
  const [transcriptOpen, setTranscriptOpen] = useState(false)
  const [titleEditing, setTitleEditing] = useState(false)
  const [titleDraft, setTitleDraft] = useState('')
  const [titleSaving, setTitleSaving] = useState(false)

  useEffect(() => {
    if (!id) return
    let cancelled = false
    api
      .get<SessionFull>(`/coach/sessions/${id}`)
      .then((s) => {
        if (cancelled) return
        setSession(s)
        setLoadState('ready')
        if (s.synthesis_kind === 'offer_decision') {
          api.get<Job[]>('/jobs').then((rows) => {
            if (!cancelled) setJobs(rows)
          }).catch(() => null)
        }
      })
      .catch((e) => {
        if (cancelled) return
        setLoadState(e instanceof ApiError && (e.status === 404 || e.status === 403) ? 'notfound' : 'error')
      })
    return () => {
      cancelled = true
    }
  }, [id])

  const saveTitle = async () => {
    if (!session || titleSaving || !titleDraft.trim()) return
    setTitleSaving(true)
    try {
      const updated = await api.patch<SessionFull>(`/coach/sessions/${session.id}/title`, {
        title: titleDraft.trim(),
      })
      setSession((prev) => (prev ? { ...prev, title: updated.title } : prev))
      setTitleEditing(false)
    } catch {
      // Keep the editor open — the draft is still there to retry.
    } finally {
      setTitleSaving(false)
    }
  }

  if (loadState === 'loading') {
    return (
      <PageContainer size="md" className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageContainer>
    )
  }

  if (loadState === 'notfound' || loadState === 'error' || !session) {
    return (
      <PageContainer size="sm" className="space-y-4">
        <Button variant="ghost" size="sm" onClick={() => nav('/coach')} className="-ml-3">
          <ArrowLeft className="h-4 w-4" /> {t('coachHistory.view.backToCoach')}
        </Button>
        <EmptyState
          title={t('coachHistory.view.notFoundTitle')}
          description={t('coachHistory.view.notFoundBody')}
        />
      </PageContainer>
    )
  }

  const contextLabel =
    session.context in CONTEXT_LABEL_KEYS
      ? t(CONTEXT_LABEL_KEYS[session.context as KnownContext])
      : session.context
  const liveRoute = LIVE_ROUTE_BY_CONTEXT[session.context] ?? '/coach'
  const hasSynthesis = session.synthesis !== null && session.synthesis_kind !== null
  const messageCount = session.messages.length

  return (
    <PageContainer size="md" className="space-y-6">
      <PageHeader
        title={
          titleEditing ? (
            <span className="flex items-center gap-1.5">
              <Input
                value={titleDraft}
                onChange={(e) => setTitleDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !titleSaving) {
                    e.preventDefault()
                    void saveTitle()
                  } else if (e.key === 'Escape') {
                    e.preventDefault()
                    setTitleEditing(false)
                  }
                }}
                maxLength={120}
                autoFocus
                disabled={titleSaving}
                className="h-8 text-base"
                aria-label={t('careerCoach.renameSession')}
              />
              <Button
                size="icon"
                variant="ghost"
                className="h-8 w-8"
                onClick={() => void saveTitle()}
                disabled={titleSaving || !titleDraft.trim()}
                aria-label={t('careerCoach.titleSave')}
              >
                <Check className="h-4 w-4" />
              </Button>
              <Button
                size="icon"
                variant="ghost"
                className="h-8 w-8"
                onClick={() => setTitleEditing(false)}
                disabled={titleSaving}
                aria-label={t('careerCoach.titleCancel')}
              >
                <X className="h-4 w-4" />
              </Button>
            </span>
          ) : (
            <span className="flex items-center gap-1.5 min-w-0">
              <span className={cn('truncate', !session.title && 'text-muted-foreground italic')}>
                {session.title || t('careerCoach.untitledSession')}
              </span>
              <Button
                size="icon"
                variant="ghost"
                className="h-7 w-7 shrink-0 text-muted-foreground hover:text-foreground"
                onClick={() => {
                  setTitleDraft(session.title ?? '')
                  setTitleEditing(true)
                }}
                title={t('careerCoach.renameSession')}
                aria-label={t('careerCoach.renameSession')}
              >
                <Pencil className="h-3.5 w-3.5" />
              </Button>
            </span>
          )
        }
        eyebrow={
          // normal-case span: eyebrow's uppercase styling is wrong for a
          // badge + date line; PageHeader renders eyebrow in a div, which
          // (unlike description's <p>) can legally contain the Badge div.
          <span className="flex items-center gap-2 normal-case tracking-normal">
            <Badge variant="secondary" className="font-normal">
              {contextLabel}
            </Badge>
            {session.status === 'closed' && (
              <span className="text-xs text-muted-foreground">
                {t('coachHistory.view.closedOn', {
                  date: new Date(session.updated_at).toLocaleDateString(),
                })}
              </span>
            )}
          </span>
        }
        breadcrumb={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => nav('/coach')}
            className="-ml-3 h-7 text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5 mr-1" /> {t('coachHistory.view.backToCoach')}
          </Button>
        }
        divider={false}
      />

      {session.status === 'open' && (
        <Alert>
          <AlertTitle>{t('coachHistory.view.openBannerTitle')}</AlertTitle>
          <AlertDescription>
            <Link to={liveRoute} className="font-medium text-primary hover:underline underline-offset-2">
              {t('coachHistory.view.openBannerLink')}
            </Link>
          </AlertDescription>
        </Alert>
      )}

      {hasSynthesis ? (
        <SynthesisSection
          kind={session.synthesis_kind as SynthesisKind}
          synthesis={session.synthesis}
          jobs={jobs}
        />
      ) : (
        <p className="text-sm text-muted-foreground">{t('coachHistory.view.noSynthesis')}</p>
      )}

      {/* Transcript — collapsed by default; the synthesis is the artifact,
          the conversation is the provenance. */}
      {messageCount > 0 && (
        <Collapsible open={transcriptOpen} onOpenChange={setTranscriptOpen}>
          <CollapsibleTrigger asChild>
            <button
              type="button"
              className="flex w-full items-center justify-between gap-3 text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground hover:text-foreground transition-colors"
              aria-expanded={transcriptOpen}
            >
              <span>
                {t('coachHistory.view.transcriptLabel')} ·{' '}
                {t('coachHistory.view.messages', { count: messageCount })}
              </span>
              <ChevronDown
                className={cn(
                  'h-3.5 w-3.5 shrink-0 transition-transform duration-200',
                  transcriptOpen && 'rotate-180',
                )}
                aria-hidden
              />
            </button>
          </CollapsibleTrigger>
          <CollapsibleContent className="mt-4 space-y-3">
            {/* sessionId={null} keeps SaveInsightButton unmounted — this is
                a read-only record, not a place to mint new proposals. */}
            <CoachMessageList
              messages={session.messages}
              loading={false}
              sessionId={null}
              compact
            />
          </CollapsibleContent>
        </Collapsible>
      )}

      {/* Art. 50 — this page replays an AI conversation and renders stored
          AI syntheses; it post-dates the original disclosure pass and
          carried no marking at all. */}
      <AiDisclosureFooter disclosureKey="coachChat.aiGeneratedNote" />
    </PageContainer>
  )
}

/** Per-kind synthesis rendering. The four program kinds reuse the exact
 * pure components their live pages render; `directions` gets a read-only
 * layout here (the /coach synthesis review is edit-oriented — TipTap
 * editors + save-to-library — which would be wrong for history). */
function SynthesisSection({
  kind,
  synthesis,
  jobs,
}: {
  kind: SynthesisKind
  synthesis: unknown
  jobs: Job[]
}) {
  const { t } = useTranslation()

  if (kind === 'negotiation') {
    return <NegotiationSynthesisView synthesis={synthesis as NegotiationSynthesis} />
  }
  if (kind === 'offer_decision') {
    return (
      <OfferDecisionSynthesisView synthesis={synthesis as OfferDecisionSynthesis} offers={jobs} />
    )
  }
  if (kind === 'promotion') {
    return <DevelopmentPlanView plan={synthesis as DevelopmentPlan} />
  }
  if (kind === 'role_fit') {
    return <RoleFitSynthesisView synthesis={synthesis as RoleFitSynthesis} />
  }

  // kind === 'directions'
  const dirs = synthesis as DirectionsSynthesis
  const directions = Array.isArray(dirs.directions) ? dirs.directions : []
  return (
    <div className="space-y-6">
      {directions.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {directions.map((d) => (
            <Card key={d.slot} className="border-hairline shadow-xs">
              <CardHeader className="pb-3">
                <CardDescription className="text-[11px] uppercase tracking-[0.06em] text-muted-foreground">
                  {d.slot.replace('_', ' ')}
                </CardDescription>
                <CardTitle className="text-base font-medium tracking-tight">{d.title}</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-muted-foreground leading-relaxed">{d.rationale}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
      {directions.map(
        (d) =>
          (d.cv_md ?? '').trim() && (
            <DirectionCvBlock key={d.slot} title={d.title} md={d.cv_md} />
          ),
      )}
      {(dirs.achievements_md ?? '').trim() && (
        <section>
          <h2 className="text-base font-medium tracking-tight text-foreground mb-3">
            {t('careerCoach.synthesis.achievementLibrary')}
          </h2>
          <MarkdownView value={dirs.achievements_md} />
        </section>
      )}
      {(dirs.positioning_md ?? '').trim() && (
        <section>
          <h2 className="text-base font-medium tracking-tight text-foreground mb-3">
            {t('careerCoach.synthesis.positioning')}
          </h2>
          <MarkdownView value={dirs.positioning_md} />
        </section>
      )}
    </div>
  )
}

/** One CV draft, collapsed by default — three full CV markdowns rendered
 * open would be a wall of prose. */
function DirectionCvBlock({ title, md }: { title: string; md: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <Collapsible open={open} onOpenChange={setOpen}>
      <CollapsibleTrigger asChild>
        <button
          type="button"
          className="flex w-full items-center justify-between gap-3 rounded-md border border-hairline bg-card px-4 py-3 text-left text-sm hover:border-primary/40 transition-colors"
          aria-expanded={open}
        >
          <span className="font-medium text-foreground">
            {t('coachHistory.view.cvDraftFor', { title })}
          </span>
          <ChevronDown
            className={cn('h-3.5 w-3.5 shrink-0 transition-transform duration-200', open && 'rotate-180')}
            aria-hidden
          />
        </button>
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-3 rounded-md border border-hairline bg-card px-4 py-3">
        <MarkdownView value={md} />
      </CollapsibleContent>
    </Collapsible>
  )
}
