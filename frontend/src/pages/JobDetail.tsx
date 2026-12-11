import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ChevronDown, ExternalLink, Handshake, Info, MoreHorizontal, Star, Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api } from '../api'
import { JobDetail as JobDetailT, MasterCV } from '../types'
import { LANGUAGE_LABELS } from '../i18n/languages'
import AssessmentView from '../components/AssessmentView'
import NotesCard from '../components/NotesCard'
import AssessmentRead from '../components/jobs/AssessmentRead'
import OutcomeChips, { OutcomeLabel } from '../components/jobs/OutcomeChips'
import { isTerminal } from '../lib/outcomes'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import TailoringView from '../components/TailoringView'
import InterviewPrepView from '../components/InterviewPrepView'
import MockInterviewView from '../components/MockInterviewView'
import CoverLetterView from '../components/CoverLetterView'
import { useAccount } from '../hooks/useAccount'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { useIsMobile } from '@/hooks/use-mobile'
import { useJobAssessmentPolling } from '../hooks/useJobAssessmentPolling'
import { useSurfaceView } from '../hooks/useSurfaceView'
import { safeHttpUrl } from '@/lib/safeUrl'
import { cn } from '@/lib/utils'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { formatDate } from '@/lib/formatDate'

const TAB_KEYS = ['overview', 'assessment', 'tailor', 'cover', 'prep', 'mock', 'structured', 'raw'] as const
type Tab = (typeof TAB_KEYS)[number]

// Literal-key map — same CustomTypeOptions-safety pattern as KanbanBoard's
// STATUS_KEYS: a Tab added without a locale key trips a TS error here,
// instead of the `as` cast silently widening to string.
const TAB_LABEL_KEYS = {
  overview: 'jobs.detail.tabs.overview',
  assessment: 'jobs.detail.tabs.assessment',
  tailor: 'jobs.detail.tabs.tailor',
  cover: 'jobs.detail.tabs.cover',
  prep: 'jobs.detail.tabs.prep',
  mock: 'jobs.detail.tabs.mock',
  structured: 'jobs.detail.tabs.structured',
  raw: 'jobs.detail.tabs.raw',
} as const satisfies Record<Tab, string>

export default function JobDetail() {
  const { id } = useParams<{ id: string }>()
  const nav = useNavigate()
  const { t } = useTranslation()
  const isMobile = useIsMobile()
  const [job, setJob] = useState<JobDetailT | null>(null)
  // Active tab lives in ?tab= so refresh/share/back keep it — same pattern
  // CareerBase and StrategyLibrary already use. Unknown values fall back
  // to overview; the default keeps the URL clean.
  const [searchParams, setSearchParams] = useSearchParams()
  const urlTab = searchParams.get('tab')
  const tab: Tab = (TAB_KEYS as readonly string[]).includes(urlTab ?? '') ? (urlTab as Tab) : 'overview'
  const setTab = (v: Tab) =>
    setSearchParams(v === 'overview' ? {} : { tab: v }, { replace: true })
  // P4 — tab-level usage; `tab` derives from ?tab=, so both the desktop
  // TabsList and the mobile Select report through this one hook.
  useSurfaceView('job_detail', tab)
  const [error, setError] = useState<string | null>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)

  const reload = useCallback(
    () => api.get<JobDetailT>(`/jobs/${id}`).then(setJob).catch((e) => setError(e.message)),
    [id],
  )
  useEffect(() => { reload() }, [reload])

  // Poll the detail endpoint while the assessment is in-flight. The
  // hook no-ops when status is terminal (succeeded / failed) and
  // cleans up its timer on unmount.
  useJobAssessmentPolling(id, job?.assessment_status, setJob)

  const confirmDelete = async () => {
    setDeleteOpen(false)
    await api.delete(`/jobs/${id}`)
    nav('/board')
  }

  if (error) return <p className="p-6 text-destructive">{error}</p>
  if (!job) {
    return (
      <PageContainer className="space-y-4">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-64 w-full" />
      </PageContainer>
    )
  }

  return (
    <PageContainer>
      <PageHeader
        title={job.title || t('jobs.detail.untitled')}
        description={
          <>
            <span className="text-foreground/80">{job.company}{job.location ? ` · ${job.location}` : ''}</span>
            {job.detected_language && (
              <span className="block text-xs text-muted-foreground mt-1">
                {t('jobs.detail.postedIn', { language: LANGUAGE_LABELS[job.detected_language] ?? job.detected_language })}
              </span>
            )}
            {safeHttpUrl(job.source_url) && (
              <a
                href={safeHttpUrl(job.source_url) ?? undefined}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs text-primary hover:underline mt-1"
              >
                <ExternalLink className="h-3 w-3" />
                {t('jobs.detail.openOriginalAd')}
              </a>
            )}
          </>
        }
        breadcrumb={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => nav('/board')}
            className="-ml-3 h-7 text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5 mr-1" />
            {t('jobs.detail.back')}
          </Button>
        }
        actions={
          <div className="flex items-center gap-2">
            {job.status === 'offer' && (
              <Button
                size="sm"
                onClick={() => nav(`/negotiate-salary?job=${job.id}`)}
              >
                <Handshake className="h-4 w-4" />
                {t('jobs.detail.negotiate')}
              </Button>
            )}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon" className="h-8 w-8 text-muted-foreground" aria-label={t('jobs.detail.moreActions')}>
                  <MoreHorizontal className="h-4 w-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem
                  onSelect={() => setDeleteOpen(true)}
                  className="text-destructive focus:text-destructive"
                >
                  <Trash2 className="h-4 w-4" />
                  {t('jobs.detail.delete')}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        }
        divider={false}
      />

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="mt-4">
        {isMobile ? (
          <Select value={tab} onValueChange={(v) => setTab(v as Tab)}>
            <SelectTrigger aria-label={t('jobs.detail.tabSelectorAria')} className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {TAB_KEYS.map((k) => (
                <SelectItem key={k} value={k}>
                  {t(TAB_LABEL_KEYS[k])}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : (
          <TabsList>
            <TabsTrigger value="overview">{t('jobs.detail.tabs.overview')}</TabsTrigger>
            <TabsTrigger value="assessment">{t('jobs.detail.tabs.assessment')}</TabsTrigger>
            <TabsTrigger value="tailor">{t('jobs.detail.tabs.tailor')}</TabsTrigger>
            <TabsTrigger value="cover">{t('jobs.detail.tabs.cover')}</TabsTrigger>
            <TabsTrigger value="prep">{t('jobs.detail.tabs.prep')}</TabsTrigger>
            <TabsTrigger value="mock">{t('jobs.detail.tabs.mock')}</TabsTrigger>
            <TabsTrigger value="structured" className="text-muted-foreground">{t('jobs.detail.tabs.structured')}</TabsTrigger>
            <TabsTrigger value="raw" className="text-muted-foreground">{t('jobs.detail.tabs.raw')}</TabsTrigger>
          </TabsList>
        )}

        <TabsContent value="overview" className="mt-5">
          {/* key by job id: remount on navigation to a different job so the
              prop-seeded edit state resets, without re-syncing on same-id
              setJob ticks (assessment polling) that would clobber edits. */}
          <Overview key={job.id} job={job} onChange={reload} />
          <NotesCard key={`notes-${job.id}`} jobId={job.id} className="mt-6" />
        </TabsContent>
        <TabsContent value="assessment" className="mt-5 space-y-4">
          {/* Plan Step 1: the four-block read + decision bar on top; the full
              report (all of today's AssessmentView, controls included) under
              one disclosure. Without a succeeded assessment the view renders
              as before — its queue / retry states stay visible. */}
          {job.assessment_status === 'succeeded' && job.assessment_json ? (
            <>
              <AssessmentRead job={job} onChange={() => reload()} />
              <FullReport>
                <AssessmentView job={job} onChange={reload} />
              </FullReport>
            </>
          ) : (
            <AssessmentView job={job} onChange={reload} />
          )}
        </TabsContent>
        <TabsContent value="tailor" className="mt-5">
          <TailoringView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="cover" className="mt-5">
          <CoverLetterView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="prep" className="mt-5">
          <InterviewPrepView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="mock" className="mt-5">
          <MockInterviewView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="raw" className="mt-5">
          <Card className="border-hairline shadow-xs">
            <CardContent className="p-5">
              <pre className="text-sm whitespace-pre-wrap text-foreground font-mono leading-relaxed">{job.raw_text}</pre>
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="structured" className="mt-5">
          <StructuredView job={job} />
        </TabsContent>
      </Tabs>

      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('jobs.detail.delete')}</AlertDialogTitle>
            <AlertDialogDescription>{t('jobs.detail.deleteConfirm')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={confirmDelete} className="bg-destructive text-destructive-foreground hover:bg-destructive/90">
              {t('jobs.detail.delete')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </PageContainer>
  )
}

type NormalizedJob = {
  remote_policy?: string
  industry?: string
  seniority?: string
  responsibilities?: string[]
  requirements?: string[]
  nice_to_have?: string[]
  tech_stack?: string[]
}

function StructuredView({ job }: { job: JobDetailT }) {
  const { t } = useTranslation()
  const n = job.normalized_json as NormalizedJob | null
  if (!n) return <p className="text-muted-foreground text-sm">{t('jobs.detail.structured.noData')}</p>

  const Section = ({ title, items }: { title: string; items?: string[] }) => {
    if (!items?.length) return null
    return (
      <div>
        <h3 className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-2">{title}</h3>
        <ul className="space-y-1">
          {items.map((item, i) => (
            <li key={i} className="text-sm text-foreground flex gap-2">
              <span className="text-muted-foreground select-none">–</span>
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <Card className="border-hairline shadow-xs">
        <CardContent className="p-5 flex flex-wrap gap-x-8 gap-y-2 text-sm">
          {n.seniority && <div><span className="text-muted-foreground">{t('jobs.detail.structured.seniority')}:</span> {n.seniority}</div>}
          {n.industry && <div><span className="text-muted-foreground">{t('jobs.detail.structured.industry')}:</span> {n.industry}</div>}
          {n.remote_policy && <div><span className="text-muted-foreground">{t('jobs.detail.structured.remote')}:</span> {n.remote_policy}</div>}
        </CardContent>
      </Card>
      <Card className="border-hairline shadow-xs">
        <CardContent className="p-5 space-y-5">
          <Section title={t('jobs.detail.structured.responsibilities')} items={n.responsibilities} />
          <Section title={t('jobs.detail.structured.requirements')} items={n.requirements} />
          <Section title={t('jobs.detail.structured.niceToHave')} items={n.nice_to_have} />
          <Section title={t('jobs.detail.structured.techStack')} items={n.tech_stack} />
        </CardContent>
      </Card>
    </div>
  )
}

function StarRating({ value, onChange }: { value: number | ''; onChange: (v: number | '') => void }) {
  const { t } = useTranslation()
  return (
    <div className="flex gap-0.5">
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          onClick={() => onChange(value === n ? '' : n)}
          aria-label={t('jobs.detail.overview.rateAria', { value: n })}
          className={cn(
            'p-0.5 transition-colors',
            value !== '' && n <= value
              ? 'text-amber-400'
              : 'text-faint hover:text-amber-300'
          )}
        >
          <Star className="h-6 w-6 fill-current" />
        </button>
      ))}
    </div>
  )
}

// Bucket B B24 — match-score band derivation (front-end mirror of the
// advisory mapping documented in backend/app/services/match_score.py).
// Used for badge colour + band label. Keep in sync with the backend
// docstring if the bands ever shift.
type MatchBandKey =
  | 'jobs.detail.overview.matchBand.exceptional'
  | 'jobs.detail.overview.matchBand.strong'
  | 'jobs.detail.overview.matchBand.solid'
  | 'jobs.detail.overview.matchBand.stretch'
  | 'jobs.detail.overview.matchBand.skip'

function matchScoreBandKey(score: number): MatchBandKey {  // : MatchBandKey return makes TS enforce the union at the return site rather than at every call site.
  if (score >= 90) return 'jobs.detail.overview.matchBand.exceptional'
  if (score >= 75) return 'jobs.detail.overview.matchBand.strong'
  if (score >= 60) return 'jobs.detail.overview.matchBand.solid'
  if (score >= 45) return 'jobs.detail.overview.matchBand.stretch'
  return 'jobs.detail.overview.matchBand.skip'
}

function matchScoreClassName(score: number): string {
  if (score >= 75) return 'text-foreground font-semibold tabular-nums'
  if (score >= 45) return 'text-foreground font-medium tabular-nums'
  return 'text-muted-foreground font-medium tabular-nums'
}

function Overview({ job, onChange }: { job: JobDetailT; onChange: () => void }) {
  const { t } = useTranslation()
  const { account } = useAccount()
  const [notes, setNotes] = useState(job.notes)
  const [energy, setEnergy] = useState<number | ''>(job.energy_rating ?? '')
  // Location is LLM-extracted at intake and sometimes wrong (e.g. an
  // inferred "Remote"); editable so the user can correct it. An empty
  // string clears the column server-side (exclude_none drops null, not "").
  const [location, setLocation] = useState(job.location ?? '')
  // Comp is editable so the user can record a range the ad omitted; once
  // saved it flows to the comparison cards and the offer-decision coach.
  const [compMin, setCompMin] = useState<number | ''>(job.comp_min ?? '')
  const [compMax, setCompMax] = useState<number | ''>(job.comp_max ?? '')
  const [currency, setCurrency] = useState(job.currency ?? '')
  // Master CVs are fetched only to resolve the recommended slot key to
  // its user-given title (same slot→title pattern as TailoringView /
  // CoverLetterView). Silent fail: the label falls back to the slot.
  const [cvs, setCvs] = useState<MasterCV[]>([])
  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs).catch(() => {})
  }, [])
  const dash = t('jobs.detail.overview.dash')
  const cvLabel = job.cv_variant_used
    ? cvs.find((c) => c.variant === job.cv_variant_used)?.title?.trim() ||
      job.cv_variant_used.replace('_', ' ')
    : null

  const save = async () => {
    if (compMin !== '' && compMax !== '' && Number(compMin) > Number(compMax)) {
      toast.error(t('jobs.detail.overview.compRangeInvalid'))
      return
    }
    const trimmedCurrency = currency.trim().toUpperCase()
    await api.patch(`/jobs/${job.id}`, {
      notes,
      location: location.trim(),
      energy_rating: energy === '' ? null : Number(energy),
      comp_min: compMin === '' ? null : Number(compMin),
      comp_max: compMax === '' ? null : Number(compMax),
      currency: trimmedCurrency === '' ? null : trimmedCurrency,
    })
    onChange()
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      <Card className="border-hairline shadow-xs">
        <CardContent className="p-5 space-y-3 text-sm">
          <h3 className="text-xs uppercase tracking-wide text-muted-foreground font-medium">{t('jobs.detail.overview.atAGlance')}</h3>
          <div><span className="text-muted-foreground">{t('jobs.detail.overview.status')}:</span> {t(`jobs.board.statuses.${job.status}` as 'jobs.board.statuses.applied')}</div>
          {isTerminal(job.status) && <OutcomeLine job={job} onChange={onChange} />}
          <div className="flex items-baseline gap-2">
            <span className="text-muted-foreground">{t('jobs.detail.overview.match')}:</span>
            {job.match_score !== null ? (
              <>
                <span className={matchScoreClassName(job.match_score)}>
                  {job.match_score}
                </span>
                <span className="text-muted-foreground text-xs">/ 100</span>
                <span className="text-muted-foreground text-xs">
                  · {t(matchScoreBandKey(job.match_score))}
                </span>
                <TooltipProvider delayDuration={150}>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        aria-label={t('jobs.assessment.scoreInfoLabel')}
                        className="inline-flex self-center rounded-sm text-faint transition-colors hover:text-primary focus-visible:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                      >
                        <Info className="h-3.5 w-3.5" />
                      </button>
                    </TooltipTrigger>
                    <TooltipContent side="bottom" align="start" className="max-w-xs text-xs leading-relaxed">
                      {t('jobs.assessment.scoreTooltip')}
                    </TooltipContent>
                  </Tooltip>
                </TooltipProvider>
              </>
            ) : (
              <span>{dash}</span>
            )}
          </div>
          <div><span className="text-muted-foreground">{t('jobs.detail.overview.fit')}:</span> {job.fit_score ?? dash} / 10</div>
          <div><span className="text-muted-foreground">{t('jobs.detail.overview.tier')}:</span> {job.tier ?? dash}</div>
          <div>
            <span className="text-muted-foreground">{t('jobs.detail.overview.recommendedCv')}:</span>{' '}
            {cvLabel ? (
              <Link to="/strategy?tab=cvs" className="underline underline-offset-2 hover:text-primary">
                {cvLabel}
              </Link>
            ) : (
              dash
            )}
          </div>
          <div><span className="text-muted-foreground">{t('jobs.detail.overview.created')}:</span> {formatDate(job.created_at)}</div>
          <div><span className="text-muted-foreground">{t('jobs.detail.overview.applied')}:</span> {job.applied_at ? formatDate(job.applied_at) : dash}</div>
        </CardContent>
      </Card>
      <Card className="border-hairline shadow-xs">
        <CardContent className="p-5 space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="location" className="text-xs uppercase tracking-wide text-muted-foreground">{t('jobs.detail.overview.location')}</Label>
            <Input
              id="location"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder={t('jobs.detail.overview.locationPlaceholder')}
              aria-label={t('jobs.detail.overview.location')}
              maxLength={200}
            />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs uppercase tracking-wide text-muted-foreground">{t('jobs.detail.overview.energyRating')}</Label>
            <StarRating value={energy} onChange={setEnergy} />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs uppercase tracking-wide text-muted-foreground">{t('jobs.detail.overview.comp')}</Label>
            <div className="flex items-center gap-2">
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                value={compMin}
                onChange={(e) => setCompMin(e.target.value === '' ? '' : Number(e.target.value))}
                placeholder={t('jobs.detail.overview.compMin')}
                aria-label={t('jobs.detail.overview.compMin')}
                className="w-32"
              />
              <span className="text-muted-foreground">{dash}</span>
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                value={compMax}
                onChange={(e) => setCompMax(e.target.value === '' ? '' : Number(e.target.value))}
                placeholder={t('jobs.detail.overview.compMax')}
                aria-label={t('jobs.detail.overview.compMax')}
                className="w-32"
              />
              <Input
                value={currency}
                onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                placeholder={t('jobs.detail.overview.currencyPlaceholder')}
                aria-label={t('jobs.detail.overview.currency')}
                maxLength={8}
                className="w-20"
              />
            </div>
            <p className="text-xs text-muted-foreground">{t('jobs.detail.overview.compHint')}</p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="notes" className="text-xs uppercase tracking-wide text-muted-foreground">{t('jobs.detail.overview.notes')}</Label>
            <Textarea
              id="notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={6}
              placeholder={t('jobs.detail.overview.notesPlaceholder')}
            />
          </div>
          <Button size="sm" onClick={save}>{t('common.save')}</Button>
        </CardContent>
      </Card>
      {account && !account.name?.trim() && (
        <p className="md:col-span-2 text-xs text-muted-foreground">
          {t('jobs.downloads.addNameForFilenames')}
        </p>
      )}
    </div>
  )
}


/** Disclosure around the full assessment report (plan Step 1). Collapsed by
 * default: the four-block read above it is the read; this is the evidence. */
function FullReport({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <Collapsible open={open} onOpenChange={setOpen}>
      <CollapsibleTrigger asChild>
        <button
          type="button"
          className="eyebrow flex w-full items-center justify-between gap-3 hover:text-foreground transition-colors"
          aria-expanded={open}
        >
          <span>{t('jobs.assessment.read.fullReport')}</span>
          <ChevronDown className={cn('h-3.5 w-3.5 shrink-0 transition-transform duration-200', open && 'rotate-180')} aria-hidden />
        </button>
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-4">{children}</CollapsibleContent>
    </Collapsible>
  )
}

/** The outcome on a closed role / offer, inside At a glance: the recorded
 * chip with a Change link, or the chips when nothing is recorded yet. */
function OutcomeLine({ job, onChange }: { job: JobDetailT; onChange: () => void }) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(false)
  if (job.outcome_reason && !editing) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground">{t('jobs.outcome.line')}:</span>
        <OutcomeLabel reason={job.outcome_reason} driver={job.pass_driver} />
        {job.outcome_recorded_at && (
          <span className="text-xs text-faint">
            {t('jobs.outcome.recordedOn', { date: formatDate(job.outcome_recorded_at, { dateStyle: 'medium' }) })}
          </span>
        )}
        <button type="button" onClick={() => setEditing(true)} className="text-xs text-muted-foreground hover:text-primary underline-offset-2 hover:underline">
          {t('jobs.outcome.edit')}
        </button>
        {job.outcome_note && <p className="w-full text-xs text-muted-foreground italic">{job.outcome_note}</p>}
      </div>
    )
  }
  return (
    <OutcomeChips
      jobId={job.id}
      status={job.status}
      noSkip
      onRecorded={() => { setEditing(false); onChange() }}
    />
  )
}
