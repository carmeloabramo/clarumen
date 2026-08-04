import { useEffect, useState } from 'react'
import {
  DndContext,
  DragEndEvent,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from '@dnd-kit/core'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowUpDown, Loader2, MoreVertical, Plus, Sparkle, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Job, JobStatus } from '../types'
import { DEFAULT_SORT, SORT_OPTIONS, SortOption, isSortOption, sortJobs } from '../lib/sortJobs'
import { getLocalFlag, setLocalFlag } from '../lib/localFlags'
import AddJobModal from '../components/AddJobModal'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { EmptyState } from '@/components/app/EmptyState'
import { useIsMobile } from '@/hooks/use-mobile'
import { useSurfaceView } from '../hooks/useSurfaceView'
import { cn } from '@/lib/utils'

// localStorage flag for the multi-offer banner. Keyed against the count
// so adding a new offer to the set re-surfaces the banner — same shape
// as the WelcomeBanner pattern.
const OFFER_NUDGE_KEY = 'clarumen_offer_decision_dismissed_count'

const COLUMN_IDS: JobStatus[] = ['to_assess', 'applied', 'interview', 'offer', 'rejected']

// Sort choice persists per device via the localFlags helper (B17
// convention). Stores the SortOption id; unknown stored values (e.g. an
// option removed in a future release) fall back to the default.
const KANBAN_SORT_KEY = 'clarumen_kanban_sort'

// Literal-key map — same CustomTypeOptions-safety pattern as STATUS_KEYS
// below: a SortOption added without a locale key trips a TS error here.
const SORT_OPTION_KEYS = {
  date_desc: 'jobs.board.sort.options.date_desc',
  fit_desc: 'jobs.board.sort.options.fit_desc',
  title_asc: 'jobs.board.sort.options.title_asc',
} as const satisfies Record<SortOption, string>

// Explicit literal-key map so a future JobStatus value added without a matching
// locale key trips a TypeScript error at the point of definition. A
// template-literal `t(\`...${id}\`)` would widen to `string` and skip the
// CustomTypeOptions validation — see docs/13-decisions.md (2026-05-13).
const STATUS_KEYS = {
  to_assess: 'jobs.board.statuses.to_assess',
  applied: 'jobs.board.statuses.applied',
  interview: 'jobs.board.statuses.interview',
  offer: 'jobs.board.statuses.offer',
  rejected: 'jobs.board.statuses.rejected',
} as const satisfies Record<JobStatus, string>

// Sage-monochrome tier badge classes — replaces the prior emerald/blue/amber
// traffic-light treatment. A: filled sage. B: soft sage tint. C: muted
// outline. Discriminability comes from intensity/shape, not hue, per the
// calm-system brief (one accent, used sparingly).
//
// Param is narrowed to the literal union from `Job.tier` so TS enforces
// exhaustiveness at the call site — if a future tier value is added,
// every consumer trips a type error here rather than silently rendering
// as the C variant.
// Slice C — tiers speak the status vocabulary: A = ok (strong fit),
// B = attention (workable with gaps), C = neutral. Sage stays reserved
// for actions; v1 spent it on the A-tier badge, which made the brand
// color mean two things at once.
function tierBadgeClasses(tier: 'A' | 'B' | 'C'): string {
  if (tier === 'A') return 'bg-ok-tint text-ok font-semibold'
  if (tier === 'B') return 'bg-attention-tint text-attention font-semibold'
  // C — the explicit final branch (not a fallthrough default). The union
  // type above guarantees no unknown values reach this line.
  return 'border border-border-strong text-muted-foreground'
}

/** Stage dot per column — the pipeline's own status read at a glance. */
function columnDotClass(id: string): string {
  if (id === 'offer') return 'bg-ok'
  if (id === 'interview') return 'bg-primary'
  if (id === 'applied') return 'bg-attention'
  if (id === 'rejected') return 'bg-border-strong'
  return 'bg-faint'
}

export default function KanbanBoard() {
  const { t } = useTranslation()
  useSurfaceView('board')
  const isMobile = useIsMobile()
  const [jobs, setJobs] = useState<Job[]>([])
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [hiddenCols, setHiddenCols] = useState<Set<JobStatus>>(new Set())
  const [sortKey, setSortKey] = useState<SortOption>(() => {
    const stored = getLocalFlag(KANBAN_SORT_KEY)
    return isSortOption(stored) ? stored : DEFAULT_SORT
  })

  const setSortAndPersist = (opt: SortOption) => {
    setLocalFlag(KANBAN_SORT_KEY, opt)
    setSortKey(opt)
  }
  // KeyboardSensor (WCAG 2.1.1): Enter/Space picks a card up, arrow keys
  // move it in 25px steps, Enter drops. The cards already expose
  // role="button" + aria-roledescription via useDraggable's attributes.
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor),
  )

  const columns: { id: JobStatus; label: string }[] = COLUMN_IDS.map((id) => ({
    id,
    label: t(STATUS_KEYS[id]),
  }))

  const reload = () => api.get<Job[]>('/jobs').then(setJobs).catch((e) => setError(e.message))

  useEffect(() => { reload() }, [])

  const changeStatus = async (jobId: string, target: JobStatus) => {
    const job = jobs.find((j) => j.id === jobId)
    if (!job || job.status === target) return
    setJobs((prev) => prev.map((j) => (j.id === jobId ? { ...j, status: target } : j)))
    try {
      await api.patch(`/jobs/${jobId}/status`, { status: target })
    } catch (err) {
      setError((err as Error).message)
      reload()
    }
  }

  const onDragEnd = async (e: DragEndEvent) => {
    const jobId = String(e.active.id)
    const target = e.over?.id as JobStatus | undefined
    if (!target) return
    await changeStatus(jobId, target)
  }

  const toggleCol = (id: JobStatus) => {
    setHiddenCols((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id); else next.add(id)
      return next
    })
  }

  // Multi-offer banner — surfaces when the user has >=2 jobs in 'offer'
  // status. Dismissed value stores the count it was dismissed at; if a
  // new offer joins (count increases), the banner re-appears.
  const [dismissedAtCount, setDismissedAtCount] = useState<number | null>(() => {
    const v = getLocalFlag(OFFER_NUDGE_KEY)
    return v ? Number(v) : null
  })
  const offerCount = jobs.filter((j) => j.status === 'offer').length
  const showOfferBanner =
    offerCount >= 2 && (dismissedAtCount === null || offerCount > dismissedAtCount)

  const dismissOfferBanner = () => {
    setLocalFlag(OFFER_NUDGE_KEY, String(offerCount))
    setDismissedAtCount(offerCount)
  }

  const q = search.toLowerCase()
  // Single apply point: the pre-sorted array feeds both the desktop
  // columns and the mobile list (each just filters by status).
  const filteredJobs = sortJobs(
    jobs.filter((j) => !q || `${j.title} ${j.company}`.toLowerCase().includes(q)),
    sortKey
  )

  const visibleCols = columns.filter((c) => !hiddenCols.has(c.id))

  return (
    <div className="p-3 sm:p-6">
      <div className="flex items-center justify-between mb-3">
        <h1 className="text-2xl font-medium tracking-tight text-foreground">{t('jobs.board.title')}</h1>
        <Button onClick={() => setAdding(true)}>
          <Plus className="h-4 w-4" />
          {t('jobs.board.addJob')}
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3 mb-4">
        <Input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t('jobs.board.searchPlaceholder')}
          className="w-full sm:w-56"
        />
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant="outline"
              size="sm"
              className="h-9 sm:h-9"
              aria-label={t('jobs.board.sort.label')}
            >
              <ArrowUpDown className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">
                {t('jobs.board.sort.trigger', { label: t(SORT_OPTION_KEYS[sortKey]) })}
              </span>
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
              {t('jobs.board.sort.menuLabel')}
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuRadioGroup
              value={sortKey}
              onValueChange={(v) => { if (isSortOption(v)) setSortAndPersist(v) }}
            >
              {SORT_OPTIONS.map((opt) => (
                <DropdownMenuRadioItem key={opt} value={opt}>
                  {t(SORT_OPTION_KEYS[opt])}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
        <div className="flex gap-1 flex-wrap">
          {columns.map((col) => (
            <Button
              key={col.id}
              size="sm"
              variant={hiddenCols.has(col.id) ? 'ghost' : 'outline'}
              onClick={() => toggleCol(col.id)}
              className={cn(
                'h-7 text-xs',
                hiddenCols.has(col.id) && 'text-faint'
              )}
            >
              {col.label}
            </Button>
          ))}
        </div>
      </div>

      {error && <p className="text-sm text-destructive mb-3">{error}</p>}

      {showOfferBanner && (
        <Alert className="mb-4 bg-accent/60 border-primary/40 pr-2 flex items-start gap-3">
          <Sparkle className="h-4 w-4 mt-0.5 text-primary" />
          <div className="flex-1">
            <AlertTitle>{t('jobs.board.multiOfferBanner.title', { count: offerCount })}</AlertTitle>
            <AlertDescription>
              {t('jobs.board.multiOfferBanner.body', { count: offerCount })}
            </AlertDescription>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <Button asChild size="sm">
              <Link to="/decide-offer">{t('jobs.board.multiOfferBanner.cta')}</Link>
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={dismissOfferBanner}
              aria-label={t('jobs.board.multiOfferBanner.dismiss')}
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </Alert>
      )}

      {jobs.length === 0 ? (
        <EmptyState
          title={t('jobs.board.emptyState')}
          action={
            <Button onClick={() => setAdding(true)}>
              <Plus className="h-4 w-4" />
              {t('jobs.board.addJob')}
            </Button>
          }
        />
      ) : isMobile ? (
        <MobileJobList
          visibleCols={visibleCols}
          filteredJobs={filteredJobs}
          onChangeStatus={changeStatus}
          columns={columns}
        />
      ) : (
        <DndContext sensors={sensors} onDragEnd={onDragEnd}>
          <div className="grid gap-4" style={{ gridTemplateColumns: `repeat(${visibleCols.length}, minmax(0, 1fr))` }}>
            {visibleCols.map((col) => (
              <Column key={col.id} id={col.id} label={col.label} jobs={filteredJobs.filter((j) => j.status === col.id)} />
            ))}
          </div>
        </DndContext>
      )}

      {adding && (
        <AddJobModal
          onClose={() => setAdding(false)}
          onCreated={() => { setAdding(false); reload() }}
        />
      )}
    </div>
  )
}

function Column({ id, label, jobs }: { id: JobStatus; label: string; jobs: Job[] }) {
  const { isOver, setNodeRef } = useDroppable({ id })
  return (
    <div
      ref={setNodeRef}
      className={cn(
        'bg-surface-1 border border-hairline rounded-lg p-3 min-h-[60vh] transition-colors',
        isOver && 'ring-2 ring-primary/40 border-primary/40'
      )}
    >
      <div className="flex justify-between items-center mb-4 px-1">
        <span className="eyebrow flex items-center gap-1.5">
          <span className={cn('h-2 w-2 rounded-full shrink-0', columnDotClass(id))} aria-hidden />
          {label}
        </span>
        <span className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full bg-background border border-hairline text-[10px] font-medium tabular-nums text-muted-foreground">
          {jobs.length}
        </span>
      </div>
      <div className="space-y-2">
        {jobs.map((j) => (
          <JobCard key={j.id} job={j} />
        ))}
      </div>
    </div>
  )
}

function MobileJobList({
  visibleCols,
  filteredJobs,
  onChangeStatus,
  columns,
}: {
  visibleCols: { id: JobStatus; label: string }[]
  filteredJobs: Job[]
  onChangeStatus: (jobId: string, target: JobStatus) => void
  columns: { id: JobStatus; label: string }[]
}) {
  return (
    <div className="space-y-5">
      {visibleCols.map((col) => {
        const list = filteredJobs.filter((j) => j.status === col.id)
        if (list.length === 0) return null
        return (
          <section key={col.id}>
            <div className="sticky top-0 bg-background z-10 flex items-baseline gap-2 border-b border-border py-2 mb-2">
              <h2 className="text-sm font-medium text-foreground">{col.label}</h2>
              <span className="text-xs text-muted-foreground">{list.length}</span>
            </div>
            <div className="space-y-2">
              {list.map((j) => (
                <MobileJobCard
                  key={j.id}
                  job={j}
                  columns={columns}
                  onChangeStatus={onChangeStatus}
                />
              ))}
            </div>
          </section>
        )
      })}
    </div>
  )
}

function MobileJobCard({
  job,
  columns,
  onChangeStatus,
}: {
  job: Job
  columns: { id: JobStatus; label: string }[]
  onChangeStatus: (jobId: string, target: JobStatus) => void
}) {
  const { t } = useTranslation()
  const nav = useNavigate()

  return (
    <div
      onClick={() => nav(`/jobs/${job.id}`)}
      className={cn(
        'bg-card border border-hairline rounded-md p-3 text-sm shadow-xs flex gap-2 items-start',
        job.status === 'rejected' && 'opacity-60'
      )}
    >
      <div className="flex-1 min-w-0">
        <div className="font-medium line-clamp-2 text-card-foreground">
          {job.title || t('jobs.board.untitled')}
        </div>
        <div className="text-xs text-muted-foreground truncate">{job.company}</div>
        {job.location && (
          <div className="text-xs text-faint truncate">{job.location}</div>
        )}
        <div className="flex flex-wrap gap-2 mt-2 text-xs items-center">
          {(job.assessment_status === 'pending' || job.assessment_status === 'running') && (
            <span className="inline-flex items-center gap-1 text-muted-foreground">
              <Loader2 className="h-3 w-3 animate-spin" />
              {t('jobs.board.assessing')}
            </span>
          )}
          {job.fit_score !== null && (
            <Badge variant="secondary" className="font-normal">
              {t('jobs.board.fitBadge', { score: job.fit_score })}
            </Badge>
          )}
          {job.tier && (
            <span className={cn('inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium', tierBadgeClasses(job.tier))}>
              {t('jobs.board.tierBadge', { tier: job.tier })}
            </span>
          )}
        </div>
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger asChild onClick={(e) => e.stopPropagation()}>
          <Button
            variant="ghost"
            size="icon"
            className="shrink-0 -mr-1 -mt-1"
            aria-label={t('jobs.board.changeStatus')}
          >
            <MoreVertical className="h-4 w-4" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuLabel>{t('jobs.board.changeStatus')}</DropdownMenuLabel>
          <DropdownMenuSeparator />
          {columns.map((col) => (
            <DropdownMenuItem
              key={col.id}
              disabled={col.id === job.status}
              onClick={() => onChangeStatus(job.id, col.id)}
            >
              {col.label}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}

function JobCard({ job }: { job: Job }) {
  const { t } = useTranslation()
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: job.id })
  const nav = useNavigate()
  const style = transform
    ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` }
    : undefined

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      onClick={() => nav(`/jobs/${job.id}`)}
      className={cn(
        'bg-card border border-hairline rounded-md p-3 cursor-grab text-sm shadow-xs transition-all hover:border-border-strong hover:shadow-sm',
        isDragging && 'opacity-50',
        job.status === 'rejected' && 'opacity-60'
      )}
    >
      <div className="font-medium line-clamp-2 text-card-foreground">{job.title || t('jobs.board.untitled')}</div>
      <div className="text-xs text-muted-foreground">{job.company}</div>
      <div className="text-xs text-faint">{job.location}</div>
      <div className="flex gap-2 mt-2 text-xs items-center">
        {(job.assessment_status === 'pending' || job.assessment_status === 'running') && (
          <span className="inline-flex items-center gap-1 text-muted-foreground">
            <Loader2 className="h-3 w-3 animate-spin" />
            {t('jobs.board.assessing')}
          </span>
        )}
        {job.fit_score !== null && (
          <Badge variant="secondary" className="font-normal">
            {t('jobs.board.fitBadge', { score: job.fit_score })}
          </Badge>
        )}
        {job.tier && (
          <span className={cn('inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium', tierBadgeClasses(job.tier))}>
            {t('jobs.board.tierBadge', { tier: job.tier })}
          </span>
        )}
      </div>
      {/* Slice C — fit bar: state legible at a squint, colored by tier. */}
      {job.fit_score !== null && (
        <div className="mt-2.5 h-1 rounded-full bg-secondary overflow-hidden" aria-hidden>
          <div
            className={cn(
              'h-full rounded-full',
              job.tier === 'A' ? 'bg-ok' : job.tier === 'B' ? 'bg-attention' : 'bg-border-strong',
            )}
            style={{ width: `${Math.min(100, Math.max(0, job.fit_score * 10))}%` }}
          />
        </div>
      )}
    </div>
  )
}
