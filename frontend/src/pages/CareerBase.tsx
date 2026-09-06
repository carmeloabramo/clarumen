import { useCallback, useEffect, useRef, useState } from 'react'
import UpgradePrompt from '../components/UpgradePrompt'
import { parseQuotaError, type QuotaError } from '../lib/quotaErrors'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronDown, ChevronRight, Loader2, MapPin, MessageCircle, Pencil, Plus, Sparkles, Target, Trash2, Upload, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import FloatingCoach from '../components/FloatingCoach'
import CoachProposalsReview from '../components/CoachProposalsReview'
import CoachProposalsPill from '../components/CoachProposalsPill'
import { useCoachProposals } from '../hooks/useCoachProposals'
import { useSurfaceView } from '../hooks/useSurfaceView'
import RoleEditModal, {
  type LinkedAchievement,
  type Role,
} from '../components/RoleEditModal'
import BackgroundSections from '../components/BackgroundSections'
import ProfileCard from '../components/ProfileCard'
import { PersonalityTestsBody } from './PersonalityTests'
import type { CareerBase as CareerBaseType } from '../types'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { isFlagSet, setLocalFlag } from '@/lib/localFlags'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState } from '@/components/app/EmptyState'

type Tab = 'roles' | 'how' | 'background' | 'import'

/** `?tab=` values accepted from links. `edit` was the pre-2026-09-06 name of
 * the roles tab; anything unknown lands there so old links keep working. */
function parseTab(raw: string | null): Tab {
  if (raw === 'how' || raw === 'background' || raw === 'import') return raw
  return 'roles'
}

// Import endpoints now persist content_md AND auto-extract roles in the same
// request (see backend _persist_imported_content). `extract_attempted` is true
// when auto-extract ran (career base was empty); with roles_created === 0 that
// means import found no roles / failed — surface it rather than leave a silent
// empty list. `extract_attempted` false ⇒ skipped because roles already exist.
type ImportResponse = {
  content_md: string
  roles_created: number
  roles_skipped: number
  achievements_created: number
  extract_attempted: boolean
  extract_failed: boolean
  contact_updated: number
}

const NUDGE_KEY = 'clarumen_career_enrich_nudge_dismissed_at'
const OPTIMIZER_INTRO_DISMISS_KEY = 'clarumen_optimizer_intro_dismissed_at'

export default function CareerBase() {
  const { t } = useTranslation()
  useSurfaceView('career_base')
  const [searchParams] = useSearchParams()
  const initialTab = parseTab(searchParams.get('tab'))
  // `from=onboarding` is the Bucket B B17 trigger for the Optimizer first-wow
  // intro card. Intentionally persists in the URL after `replace: true` so a
  // user bookmarking this URL will see the intro card on fresh devices until
  // they dismiss — that's the intended UX, not a bug to "fix" by stripping
  // the param.
  const fromOnboarding = searchParams.get('from') === 'onboarding'
  const [tab, setTab] = useState<Tab>(initialTab)
  const [doc, setDoc] = useState<CareerBaseType | null>(null)
  const [loading, setLoading] = useState(true)
  const [coachOpen, setCoachOpen] = useState(false)
  const [coachHint, setCoachHint] = useState<string | undefined>(undefined)
  const [showImportNudge, setShowImportNudge] = useState(false)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [rolesRefreshKey, setRolesRefreshKey] = useState(0)
  const [profileRefreshKey, setProfileRefreshKey] = useState(0)

  const {
    proposals,
    loading: proposalsLoading,
    refresh: refreshProposals,
  } = useCoachProposals()

  useEffect(() => {
    api.get<CareerBaseType>('/career-base').then((d) => {
      setDoc(d)
      setLoading(false)
    })
  }, [])

  // Follow the URL when it changes while mounted (a Home tile linking to
  // ?tab=how from this same page, or the /personality redirect). Manual
  // tab clicks don't write the URL, so this only fires on real navigation.
  useEffect(() => {
    setTab(parseTab(searchParams.get('tab')))
  }, [searchParams])

  // Import persists the cleaned content_md server-side (see
  // _persist_imported_content) and returns it. Push the value into local state
  // so RolesPanel's `hasLegacyContent` prop flips truthy and the "Reformat my
  // career base" banner appears — the user one-click extracts that markdown
  // (read back from the server) into structured roles. Also surfaces the
  // first-import coach nudge unless the user has dismissed it before.
  const handleNewContent = (md: string) => {
    setDoc({ content_md: md })
    setTab('roles')
    window.scrollTo(0, 0)
    // Import auto-extracts roles server-side; bump the refresh key so the roles
    // panel re-fetches. On success it shows the new roles (no manual "Reformat"
    // click); if extraction found nothing or failed, the panel falls back to
    // its empty state + reformat banner and ImportPanel toasts the guidance.
    setRolesRefreshKey(k => k + 1)
    if (!isFlagSet(NUDGE_KEY)) {
      setShowImportNudge(true)
    }
  }

  const dismissImportNudge = () => {
    setShowImportNudge(false)
    setLocalFlag(NUDGE_KEY)
  }

  const openCoachWithHint = (hint: string) => {
    setCoachHint(hint)
    setCoachOpen(true)
  }

  const handleAskCoach = (role: Role) => {
    openCoachWithHint(
      t('floatingCoach.openingHintCareerBaseDeeperRole', {
        title: role.title,
        company: role.company,
      }),
    )
  }

  if (loading) {
    return (
      <PageContainer className="space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-4 w-96" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-96 w-full" />
      </PageContainer>
    )
  }

  const isEmpty = !doc?.content_md?.trim()

  return (
    <PageContainer>
      <PageHeader title={t('careerBase.title')} description={t('careerBase.subtitle')} divider={false} />

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="w-full">
        <TabsList>
          <TabsTrigger value="roles">{t('careerBase.tabs.roles')}</TabsTrigger>
          <TabsTrigger value="how">{t('careerBase.tabs.how')}</TabsTrigger>
          <TabsTrigger value="background">{t('careerBase.tabs.background')}</TabsTrigger>
          <TabsTrigger value="import">{t('careerBase.tabs.import')}</TabsTrigger>
        </TabsList>

        <TabsContent value="roles" className="mt-5 space-y-4">
          <p className="text-sm text-muted-foreground">
            {t('careerBase.discovery.editOrAskCoach')}
          </p>
          <ProfileCard key={profileRefreshKey} />
          {showImportNudge && (
            <Alert className="bg-accent/60 border-primary/40 pr-2 flex items-start gap-3">
              <MessageCircle className="h-4 w-4 mt-0.5" />
              <div className="flex-1">
                <AlertTitle>{t('careerBase.firstImportNudge.title')}</AlertTitle>
                <AlertDescription>
                  {t('careerBase.firstImportNudge.body')}
                </AlertDescription>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                <Button
                  size="sm"
                  onClick={() => {
                    openCoachWithHint(t('floatingCoach.openingHintCareerBaseFirstImport'))
                    dismissImportNudge()
                  }}
                >
                  {t('careerBase.firstImportNudge.askCoach')}
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={dismissImportNudge}
                  aria-label={t('careerBase.firstImportNudge.dismiss')}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
            </Alert>
          )}
          {proposals && proposals.length > 0 && (
            <CoachProposalsPill count={proposals.length} onReview={() => setReviewOpen(true)} />
          )}
          <RolesPanel
            hasLegacyContent={!isEmpty}
            onImportClick={() => setTab('import')}
            onAskCoach={handleAskCoach}
            refreshKey={rolesRefreshKey}
          />
        </TabsContent>

        {/* Assessments moved in from the rail (2026-09-06, plan Step 0c): the
            same page body, mounted as a tab. /personality redirects here. */}
        <TabsContent value="how" className="mt-5 space-y-4">
          <p className="text-sm text-muted-foreground">{t('careerBase.howIntro')}</p>
          <PersonalityTestsBody embedded />
        </TabsContent>

        <TabsContent value="background" className="mt-5">
          <BackgroundSections />
        </TabsContent>

        <TabsContent value="import" className="mt-5">
          <ImportPanel onLoad={handleNewContent} showOnboardingIntro={fromOnboarding} onProfileRefresh={() => setProfileRefreshKey(k => k + 1)} />
        </TabsContent>
      </Tabs>

      <FloatingCoach
        context="career_base"
        open={coachOpen}
        onOpenChange={setCoachOpen}
        openingHint={coachHint ?? t('floatingCoach.openingHintCareerBase')}
        placeholder={t('floatingCoach.placeholderCareerBase')}
        onProposalsExtracted={() => {
          // The /extract POST already blocks on Sonnet completion before
          // firing this callback, so proposals are persisted by the time
          // we get here — no need for a setTimeout. Pull and show.
          refreshProposals().then(() => setReviewOpen(true))
        }}
      />

      <CoachProposalsReview
        open={reviewOpen}
        onOpenChange={setReviewOpen}
        proposals={proposals}
        loading={proposalsLoading}
        onResolved={() => {
          refreshProposals()
          setRolesRefreshKey(k => k + 1)
        }}
      />
    </PageContainer>
  )
}

// ---------------------------------------------------------------------------
// Roles panel — structured timeline
// ---------------------------------------------------------------------------

function formatDateRange(start: string, end: string | null, locale: string, presentLabel: string): string {
  const fmt = (iso: string) => {
    const d = new Date(iso)
    return d.toLocaleDateString(locale, { month: 'short', year: 'numeric' })
  }
  return `${fmt(start)} – ${end ? fmt(end) : presentLabel}`
}

function RolesPanel({
  hasLegacyContent,
  onImportClick,
  onAskCoach,
  refreshKey,
}: {
  hasLegacyContent: boolean
  onImportClick: () => void
  onAskCoach?: (role: Role) => void
  /** Bumped by the parent when an external action (e.g. accepting a coach
   * proposal) mutated a role. Triggers a re-fetch so the timeline shows
   * the latest bullets without a full page reload. */
  refreshKey?: number
}) {
  const { t } = useTranslation()
  const [roles, setRoles] = useState<Role[] | null>(null)
  const [achievementsByRole, setAchievementsByRole] = useState<Record<string, LinkedAchievement[]>>({})
  const [extracting, setExtracting] = useState(false)
  const [hasBeenExtracted, setHasBeenExtracted] = useState(false)
  const [editing, setEditing] = useState<Role | null | undefined>(undefined)
  const [pendingDelete, setPendingDelete] = useState<Role | null>(null)

  // Phase E slice 5: fetch the achievements library at the parent level so
  // opening RoleEditModal N times doesn't trigger N fetches (Phase C
  // postmortem lesson — parent owns related-row fetches). Factored out so
  // handleSaved can re-pull after a manual create auto-extracts achievements.
  const fetchAchievements = useCallback(() => {
    api
      .get<Array<LinkedAchievement & { role_id: string | null }>>('/strategy/achievements/items')
      .then(rows => {
        const byRole: Record<string, LinkedAchievement[]> = {}
        for (const a of rows) {
          if (a.role_id) {
            ;(byRole[a.role_id] ??= []).push({ id: a.id, title: a.title, metric: a.metric })
          }
        }
        setAchievementsByRole(byRole)
      })
      .catch(() => setAchievementsByRole({}))
  }, [])

  useEffect(() => {
    api.get<Role[]>('/career-base/roles').then(setRoles).catch(() => setRoles([]))
    fetchAchievements()
  }, [refreshKey, fetchAchievements])

  const runExtraction = async () => {
    setExtracting(true)
    try {
      const res = await api.post<{ created: number; skipped: number }>(
        '/career-base/roles/extract-from-markdown',
      )
      const fresh = await api.get<Role[]>('/career-base/roles')
      setRoles(fresh)
      // One-shot per session regardless of {created, skipped} — even an empty
      // result means we've tried and the banner shouldn't reappear without a
      // fresh page load. Survives the stale-parent-doc edge case where
      // `hasLegacyContent` would otherwise stay truthy after a no-op extract.
      setHasBeenExtracted(true)
      const base = t('careerBase.timeline.reformatSuccess', { count: res.created })
      const suffix =
        res.skipped > 0 ? t('careerBase.timeline.reformatSkippedSuffix', { count: res.skipped }) : ''
      toast.success(base + suffix)
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('careerBase.timeline.reformatFailed'))
    } finally {
      setExtracting(false)
    }
  }

  const handleSaved = (saved: Role) => {
    setRoles(prev => {
      if (!prev) return [saved]
      const idx = prev.findIndex(r => r.id === saved.id)
      if (idx === -1) return [saved, ...prev].sort(byStartDateDesc)
      const next = [...prev]
      next[idx] = saved
      return next.sort(byStartDateDesc)
    })
    setEditing(undefined)
    // A manual create auto-extracts achievements from the pasted summary; when
    // any landed, re-pull the library so they show under the role and tell the
    // user how many were found. Edits/updates report 0 and keep the plain toast.
    const extracted = saved.achievements_created ?? 0
    if (extracted > 0) {
      fetchAchievements()
      toast.success(t('careerBase.timeline.roleSavedWithAchievements', { count: extracted }))
    } else {
      toast.success(t('careerBase.timeline.roleSaved'))
    }
  }

  const confirmDelete = async () => {
    const role = pendingDelete
    if (!role) return
    setPendingDelete(null)
    try {
      await api.delete(`/career-base/roles/${role.id}`)
      setRoles(prev => (prev ? prev.filter(r => r.id !== role.id) : prev))
      toast.success(t('careerBase.timeline.roleDeleted'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('careerBase.timeline.deleteFailed'))
    }
  }

  if (roles === null) {
    return (
      <div className="space-y-3">
        {[1, 2, 3].map(i => (
          <Skeleton key={i} className="h-24 w-full" />
        ))}
      </div>
    )
  }

  const showMigration = roles.length === 0 && hasLegacyContent && !hasBeenExtracted

  return (
    <div className="space-y-4">
      {showMigration && (
        <Alert className="bg-accent/60 border-primary/40">
          <Sparkles className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between gap-4">
            <span>{t('careerBase.timeline.migrationBanner')}</span>
            <Button onClick={runExtraction} disabled={extracting} size="sm">
              {extracting
                ? t('careerBase.timeline.reformatting')
                : t('careerBase.timeline.reformatButton')}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center justify-between sm:pr-40 2xl:pr-0">
        <p className="text-sm text-muted-foreground">
          {roles.length === 0
            ? t('careerBase.timeline.noRolesYet')
            : t('careerBase.timeline.rolesCount', { count: roles.length })}
        </p>
        <Button size="sm" onClick={() => setEditing(null)}>
          <Plus className="h-4 w-4" /> {t('careerBase.timeline.addRole')}
        </Button>
      </div>

      {roles.length === 0 && !showMigration && (
        <EmptyState
          title={
            <>
              {t('careerBase.timeline.emptyStatePrefix')}
              <button type="button" onClick={onImportClick} className="underline text-primary">
                {t('careerBase.timeline.emptyStateLink')}
              </button>
              {t('careerBase.timeline.emptyStateSuffix')}
            </>
          }
        />
      )}

      {(() => {
        // Find current role; component handles its own dismissal state.
        const currentRole = roles.find(r => r.end_date === null)
        if (!currentRole) return null
        return <PromotionNudge key={currentRole.id} roleId={currentRole.id} title={currentRole.title} company={currentRole.company} />
      })()}

      <div className="space-y-3">
        {roles.map(role => (
          <RoleCard
            key={role.id}
            role={role}
            linkedAchievements={achievementsByRole[role.id] ?? []}
            onEdit={() => setEditing(role)}
            onDelete={() => setPendingDelete(role)}
          />
        ))}
      </div>

      <AlertDialog open={pendingDelete !== null} onOpenChange={(open) => { if (!open) setPendingDelete(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('common.delete')}</AlertDialogTitle>
            <AlertDialogDescription>
              {pendingDelete
                ? t('careerBase.timeline.deleteConfirm', {
                    title: pendingDelete.title,
                    company: pendingDelete.company,
                  })
                : ''}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={confirmDelete} className="bg-destructive text-destructive-foreground hover:bg-destructive/90">
              {t('common.delete')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {editing !== undefined && (
        <RoleEditModal
          initial={editing ?? undefined}
          linkedAchievements={editing ? (achievementsByRole[editing.id] ?? []) : []}
          onClose={() => setEditing(undefined)}
          onSaved={handleSaved}
          onAskCoach={onAskCoach ? (role) => {
            handleSaved(role)
            onAskCoach(role)
          } : undefined}
        />
      )}
    </div>
  )
}

function PromotionNudge({ roleId, title, company }: { roleId: string; title: string; company: string }) {
  const { t } = useTranslation()
  // Per-role dismissal: each current role gets its own flag so the nudge
  // re-appears when the user changes jobs (mounts a new role with a
  // different id). Lazy-initialiser pattern matches the KanbanBoard
  // multi-offer banner — localStorage is read once on mount, not on
  // every render.
  const storageKey = `clarumen_promotion_nudge_dismissed_role_${roleId}`
  const [dismissed, setDismissed] = useState(() => isFlagSet(storageKey))
  if (dismissed) return null
  const dismiss = () => {
    setLocalFlag(storageKey)
    setDismissed(true)
  }
  return (
    <Alert className="bg-accent/60 border-primary/40">
      <Target className="h-4 w-4 mt-0.5" />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <div className="flex-1 min-w-0">
          <AlertTitle>{t('careerBase.promotionNudge.title', { title, company })}</AlertTitle>
          <AlertDescription>
            {t('careerBase.promotionNudge.body')}
          </AlertDescription>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <Button
            asChild
            size="sm"
            className="h-auto min-h-9 flex-1 whitespace-normal py-1.5 text-center sm:h-9 sm:min-h-0 sm:flex-none sm:whitespace-nowrap sm:py-0 sm:text-left"
          >
            <Link to="/grow-here">{t('careerBase.promotionNudge.cta')}</Link>
          </Button>
          <Button
            variant="ghost"
            size="icon"
            onClick={dismiss}
            aria-label={t('careerBase.promotionNudge.dismiss')}
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </Alert>
  )
}

function byStartDateDesc(a: Role, b: Role): number {
  if (a.start_date !== b.start_date) return a.start_date < b.start_date ? 1 : -1
  if (a.end_date === null && b.end_date !== null) return -1
  if (b.end_date === null && a.end_date !== null) return 1
  return (b.end_date ?? '').localeCompare(a.end_date ?? '')
}

function RoleCard({
  role,
  linkedAchievements,
  onEdit,
  onDelete,
}: {
  role: Role
  linkedAchievements: LinkedAchievement[]
  onEdit: () => void
  onDelete: () => void
}) {
  const { i18n, t } = useTranslation()
  const [searchParams] = useSearchParams()
  const [expanded, setExpanded] = useState(false)
  const [highlight, setHighlight] = useState(false)
  const cardRef = useRef<HTMLDivElement | null>(null)

  // T1d inbound: when the URL carries ?roleId=THIS, scroll the card into view
  // and apply a transient highlight ring so the arrival point is obvious.
  // 100ms delay lets the role list finish rendering before we scroll. Both
  // timers are captured in the cleanup so neither can fire into a dead
  // component if the card unmounts mid-window.
  useEffect(() => {
    if (searchParams.get('roleId') !== role.id) return
    let inner: number | null = null
    const outer = window.setTimeout(() => {
      cardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      setHighlight(true)
      inner = window.setTimeout(() => setHighlight(false), 2000)
    }, 100)
    return () => {
      window.clearTimeout(outer)
      if (inner !== null) window.clearTimeout(inner)
    }
  }, [searchParams, role.id])

  const count = linkedAchievements.length
  const preview = linkedAchievements.slice(0, 3)
  return (
    <div
      ref={cardRef}
      id={`role-${role.id}`}
      className={cn(
        'group border rounded-lg p-4 transition-colors shadow-xs',
        highlight ? 'border-primary ring-2 ring-primary/40' : 'border-hairline hover:border-primary/40',
      )}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex-1 min-w-0">
          <h3 className="font-semibold text-foreground">{role.title}</h3>
          <p className="text-sm text-foreground">{role.company}</p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground mt-1">
            <span>{formatDateRange(role.start_date, role.end_date, i18n.language, t('careerBase.timeline.present'))}</span>
            {role.location && (
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3 w-3" /> {role.location}
              </span>
            )}
            {role.employment_type && (
              <span className="capitalize">{role.employment_type}</span>
            )}
          </div>
          {role.summary_bullets.length > 0 ? (
            <ul className="list-disc pl-5 text-sm text-muted-foreground mt-2 space-y-0.5">
              {role.summary_bullets.map((b, i) => (
                <li key={i}>{b}</li>
              ))}
            </ul>
          ) : role.summary ? (
            <p className="text-sm text-muted-foreground mt-2 line-clamp-2">{role.summary}</p>
          ) : null}

          {/* T1a: linked achievements expander */}
          {count > 0 ? (
            <div className="mt-3">
              <button
                onClick={() => setExpanded(e => !e)}
                className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
              >
                {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                {t('careerBase.roleCard.achievementsToggle', { count })}
              </button>
              {expanded && (
                <ul className="mt-2 space-y-1.5 pl-4">
                  {preview.map(a => (
                    <li key={a.id} className="text-sm">
                      <span className="text-foreground">{a.title}</span>
                      {a.metric && (
                        <span className="text-muted-foreground italic"> — {a.metric}</span>
                      )}
                    </li>
                  ))}
                  <li className="text-xs">
                    <Link
                      to={`/strategy?tab=achievements&roleId=${role.id}&role=${encodeURIComponent(role.title)}`}
                      className="text-primary hover:underline"
                    >
                      {t('careerBase.roleCard.viewAll')} →
                    </Link>
                  </li>
                </ul>
              )}
            </div>
          ) : (
            <p className="text-xs text-muted-foreground mt-3">
              {t('careerBase.roleCard.none')}{' '}
              <Link
                to="/strategy?tab=achievements"
                className="text-primary hover:underline"
              >
                {t('careerBase.roleCard.addOne')} →
              </Link>
            </p>
          )}
        </div>
        <div className="flex items-center gap-1 text-muted-foreground md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity">
          <Button
            variant="ghost"
            size="icon"
            onClick={onEdit}
            aria-label={t('careerBase.timeline.editRoleAria')}
          >
            <Pencil className="h-4 w-4" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            onClick={onDelete}
            aria-label={t('careerBase.timeline.deleteRoleAria')}
            className="text-muted-foreground hover:text-destructive hover:bg-destructive/10"
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Import panel
// ---------------------------------------------------------------------------

function ImportPanel({
  onLoad,
  showOnboardingIntro = false,
  onProfileRefresh,
}: {
  onLoad: (md: string) => void
  showOnboardingIntro?: boolean
  onProfileRefresh?: () => void
}) {
  const { t } = useTranslation()
  const [mode, setMode] = useState<'file' | 'paste'>('file')
  const [pasteText, setPasteText] = useState('')
  const [processing, setProcessing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [quota, setQuota] = useState<QuotaError | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const [introDismissed, setIntroDismissed] = useState(() => isFlagSet(OPTIMIZER_INTRO_DISMISS_KEY))
  const showIntro = showOnboardingIntro && !introDismissed

  // Tell the user what the import produced. roles_created > 0 → success.
  // Auto-extract ran but yielded nothing (LLM error or no parseable roles) →
  // guide them to Reformat / manual entry instead of a silent empty list.
  // extract_attempted false ⇒ roles already existed; say nothing.
  const announceImport = (data: ImportResponse, onProfileRefresh?: () => void) => {
    if (data.roles_created > 0) {
      // The description names the recovery path for a bad extraction. The
      // server's extract endpoint 409s while roles exist (deliberate
      // double-extract guard), so "delete the roles, then Reformat" is the
      // sanctioned re-run flow — previously undocumented anywhere in the UI,
      // leaving users with badly-split roles stuck.
      toast.success(t('careerBase.timeline.reformatSuccess', { count: data.roles_created }), {
        description: t('careerBase.importPanel.reviewImportedHint'),
      })
    } else if (data.extract_attempted) {
      toast.warning(t('careerBase.importPanel.noRolesDetected'))
    }
    if (data.contact_updated > 0) {
      toast.success(t('careerBase.importPanel.contactUpdated', { count: data.contact_updated }))
      onProfileRefresh?.()
    }
  }

  const processFile = async (file: File) => {
    setProcessing(true)
    setError(null)
    try {
      const form = new FormData()
      form.append('file', file)
      const data = await api.upload<ImportResponse>('/career-base/import/file', form)
      onLoad(data.content_md)
      announceImport(data, onProfileRefresh)
    } catch (e) {
      const q = parseQuotaError(e)
      if (q) { setQuota(q); }
      else setError(e instanceof Error ? e.message : t('careerBase.importPanel.processingFailed'))
    } finally {
      setProcessing(false)
    }
  }

  const processPaste = async () => {
    if (!pasteText.trim()) return
    setProcessing(true)
    setError(null)
    try {
      const data = await api.post<ImportResponse>('/career-base/import/text', { raw_text: pasteText })
      onLoad(data.content_md)
      announceImport(data, onProfileRefresh)
    } catch (e) {
      const q = parseQuotaError(e)
      if (q) { setQuota(q); }
      else setError(e instanceof Error ? e.message : t('careerBase.importPanel.processingFailed'))
    } finally {
      setProcessing(false)
    }
  }

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault()
    const file = e.dataTransfer.files[0]
    if (file) processFile(file)
  }

  return (
    <div className="max-w-2xl">
      {showIntro && (
        <div className="mb-6 rounded-lg border border-hairline bg-accent/40 px-5 py-4">
          <p className="text-[14.5px] font-medium text-foreground mb-1.5">
            {t('careerBase.optimizerIntro.title')}
          </p>
          <p className="text-[14px] leading-relaxed text-foreground/85 mb-3">
            {t('careerBase.optimizerIntro.body')}
          </p>
          <div className="flex flex-wrap gap-x-4 gap-y-2 items-center">
            <Link
              to="/coach"
              className="text-[13.5px] text-primary hover:underline underline-offset-4"
            >
              {t('careerBase.optimizerIntro.coachLink')} →
            </Link>
            <button
              type="button"
              onClick={() => {
                setLocalFlag(OPTIMIZER_INTRO_DISMISS_KEY)
                setIntroDismissed(true)
              }}
              className="text-[12.5px] text-muted-foreground hover:text-foreground"
            >
              {t('careerBase.optimizerIntro.dismiss')}
            </button>
          </div>
        </div>
      )}

      <p className="text-sm text-muted-foreground mb-5">
        {t('careerBase.importPanel.description')}
      </p>

      <div className="flex gap-2 mb-5">
        <Button
          variant={mode === 'file' ? 'default' : 'outline'}
          size="sm"
          onClick={() => setMode('file')}
        >
          {t('careerBase.importPanel.uploadFile')}
        </Button>
        <Button
          variant={mode === 'paste' ? 'default' : 'outline'}
          size="sm"
          onClick={() => setMode('paste')}
        >
          {t('careerBase.importPanel.pasteText')}
        </Button>
      </div>

      {mode === 'file' && (
        <div
          onDrop={onDrop}
          onDragOver={(e) => e.preventDefault()}
          className={cn(
            'border-2 border-dashed border-hairline rounded-lg p-10 text-center',
            'hover:border-primary/40 hover:bg-accent/30 transition-colors cursor-pointer'
          )}
          onClick={() => fileRef.current?.click()}
        >
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx"
            className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) processFile(f) }}
          />
          {processing
            ? <Loader2 className="h-8 w-8 mx-auto mb-3 text-primary animate-spin" />
            : <Upload className="h-8 w-8 mx-auto mb-3 text-muted-foreground" />
          }
          <p className="text-sm text-foreground mb-1">
            {processing ? t('careerBase.importPanel.processing') : t('careerBase.importPanel.dropPrompt')}
          </p>
          <p className="text-xs text-muted-foreground">{t('careerBase.importPanel.fileTypes')}</p>
        </div>
      )}

      {mode === 'paste' && (
        <div>
          <Textarea
            value={pasteText}
            onChange={(e) => setPasteText(e.target.value)}
            rows={14}
            placeholder={t('careerBase.importPanel.pastePlaceholder')}
            className="font-mono resize-y mb-3"
          />
          <Button onClick={processPaste} disabled={!pasteText.trim() || processing}>
            {processing && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            {processing ? t('careerBase.importPanel.processing') : t('careerBase.importPanel.cleanReview')}
          </Button>
        </div>
      )}

      {quota && <UpgradePrompt error={quota} className="mt-3" />}
      {error && <p className="text-sm text-destructive mt-3">{error}</p>}

      <p className="text-xs text-muted-foreground mt-4">
        {t('careerBase.importPanel.disclaimer')}
      </p>
    </div>
  )
}

