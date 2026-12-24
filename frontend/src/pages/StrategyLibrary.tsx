import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
// `Sparkles` (outline, three) — the pill's `Sparkle` (filled, single) now
// lives inside the shared CoachProposalsPill component
// for AI-generated content affordances. Both are intentional.
import { AlertCircle, ChevronDown, ChevronRight, ExternalLink, Loader2, MessageCircle, Pencil, Plus, Sparkles, Star, Trash2, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, ApiError, BASE } from '../api'
import { Achievements, CV_SLOTS, CVSlot, LatestSynthesisResponse, LinkedIn, MasterCV, Positioning } from '../types'
import AchievementEditModal, { type Achievement, type RoleOption } from '../components/AchievementEditModal'
import CoachProposalsReview from '../components/CoachProposalsReview'
import CoachProposalsPill from '../components/CoachProposalsPill'
import { useCoachProposals } from '../hooks/useCoachProposals'
import { useSurfaceView } from '../hooks/useSurfaceView'
import TipTapField from '../components/TipTapField'
import MarkdownView from '../components/MarkdownView'
import CvPreview from '../components/CvPreview'
import PositioningSectionedEditor from '../components/PositioningSectionedEditor'
import { hasMarkdownHeadings } from '@/lib/cv'
import { Alert, AlertDescription } from '@/components/ui/alert'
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
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState } from '@/components/app/EmptyState'
import { formatDate, formatDateTime } from '@/lib/formatDate'
import type { CareerBaseLocationState } from '@/lib/helpWithNumber'

type Tab = 'cvs' | 'achievements' | 'positioning' | 'linkedin' | 'brief'

const VALID_TABS: Tab[] = ['cvs', 'achievements', 'positioning', 'linkedin', 'brief']

export default function StrategyLibrary() {
  const { t } = useTranslation()
  const [searchParams] = useSearchParams()
  const urlTab = searchParams.get('tab') as Tab | null
  const [tab, setTab] = useState<Tab>(
    urlTab && VALID_TABS.includes(urlTab) ? urlTab : 'cvs',
  )
  // P4 — tab-level usage; every switch flows through this state (desktop
  // TabsList and any future mobile selector share the one setter).
  useSurfaceView('strategy', tab)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)

  // Coach-driven enrichment proposals can target any of three surfaces
  // (career_roles, achievements, positioning_docs). The pending pill +
  // review sheet are mounted on /career-base, /strategy AND /coach so the
  // user sees pending proposals on whichever page they happen to be on.
  const {
    proposals,
    loading: proposalsLoading,
    refresh: refreshProposals,
  } = useCoachProposals()

  return (
    <PageContainer>
      <PageHeader
        title={t('strategyLibrary.title')}
        description={t('strategyLibrary.subtitle')}
        divider={false}
      />

      {proposals && proposals.length > 0 && (
        <CoachProposalsPill
          count={proposals.length}
          onReview={() => setReviewOpen(true)}
          className="mb-4"
        />
      )}

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="w-full">
        <TabsList>
          <TabsTrigger value="cvs">{t('strategyLibrary.tabs.cvs')}</TabsTrigger>
          <TabsTrigger value="achievements">{t('strategyLibrary.tabs.achievements')}</TabsTrigger>
          <TabsTrigger value="positioning">{t('strategyLibrary.tabs.positioning')}</TabsTrigger>
          <TabsTrigger value="linkedin">{t('strategyLibrary.tabs.linkedin')}</TabsTrigger>
          <TabsTrigger value="brief">{t('strategyLibrary.tabs.brief')}</TabsTrigger>
        </TabsList>

        <TabsContent value="cvs" className="mt-6">
          <MasterCVs />
        </TabsContent>
        <TabsContent value="achievements" className="mt-6">
          <AchievementsTab key={`ach-${refreshKey}`} />
        </TabsContent>
        <TabsContent value="positioning" className="mt-6">
          <PositioningTab key={`pos-${refreshKey}`} />
        </TabsContent>
        <TabsContent value="linkedin" className="mt-6">
          <LinkedInTab />
        </TabsContent>
        <TabsContent value="brief" className="mt-6">
          <BriefTab />
        </TabsContent>
      </Tabs>

      <CoachProposalsReview
        open={reviewOpen}
        onOpenChange={setReviewOpen}
        proposals={proposals}
        loading={proposalsLoading}
        onResolved={() => {
          refreshProposals()
          // Bumping the key remounts the achievement list / positioning
          // editor so the newly-applied change shows without a manual
          // reload. Cheap because the panels just re-fetch on mount.
          setRefreshKey(k => k + 1)
        }}
      />
    </PageContainer>
  )
}

// Phase 1.7 / Phase E: extended MasterCV shape with configuration fields.
type MasterCVFull = MasterCV & {
  role_ids: string[]
  achievement_ids_by_role: Record<string, string[]>
  target_audience: string | null
  positioning_override: string | null
}

type RoleListItem = { id: string; company: string; title: string }

// "empty = all" auto-selection (mirrors the backend default in
// cv_composer.compose_master_cv). A fresh, never-configured slot auto-selects
// every role; once the slot carries a stored selection, coach provenance, or
// composed content, the stored selection is authoritative — an empty stored
// selection then means the user deliberately cleared it.
function effectiveRoleSelection(
  cv: MasterCVFull,
  roleIds: string[],
  allRoleIds: string[],
): string[] {
  const fresh =
    (cv.role_ids?.length ?? 0) === 0 && cv.config_source == null && !cv.content_md?.trim()
  return fresh && roleIds.length === 0 ? allRoleIds : roleIds
}

// An absent or empty per-role achievement list means "all of this role's
// achievements" (the auto-select default the composer fills in). An explicit
// non-empty list is the power-user's subset, honoured verbatim.
function effectiveAchievementIds(sel: string[] | undefined, allLinkedIds: string[]): string[] {
  return sel && sel.length > 0 ? sel : allLinkedIds
}

function MasterCVs() {
  const { t } = useTranslation()
  const [cvs, setCvs] = useState<MasterCVFull[]>([])
  const [active, setActive] = useState<CVSlot>('slot_1')
  const [titleDraft, setTitleDraft] = useState<string>('')
  const [targetAudience, setTargetAudience] = useState<string>('')
  const [positioningOverride, setPositioningOverride] = useState<string>('')
  const [roleIds, setRoleIds] = useState<string[]>([])
  const [achievementIdsByRole, setAchievementIdsByRole] = useState<Record<string, string[]>>({})
  const [roles, setRoles] = useState<RoleListItem[]>([])
  // Distinguishes "roles still loading" from "genuinely no roles" so the
  // empty state can't flash for a user who has roles on a slow load.
  const [rolesLoaded, setRolesLoaded] = useState(false)
  const [achievements, setAchievements] = useState<Achievement[]>([])
  const [savingConfig, setSavingConfig] = useState(false)
  const [composing, setComposing] = useState(false)
  const [savingPrimary, setSavingPrimary] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [clearConfirm, setClearConfirm] = useState(false)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  // The role/achievement editor ("power mode") is collapsed by default — the
  // composed CV is the primary content. Expanding the panel reveals the
  // auto-selected roles + achievements for hand-tuning.
  const [configOpen, setConfigOpen] = useState(false)
  // T1c: lock the markdown editor by default. Only one slot can be in
  // edit-raw mode at a time (per-page state, not per-row).
  const [editingSlot, setEditingSlot] = useState<CVSlot | null>(null)
  // `revertConfirm` holds the slot the confirm refers to. The action
  // intentionally closes over the active slot's `compose` function rather
  // than reading this value — the component renders only one slot at a
  // time, so the closure is always pointing at the right one. The stored
  // slot is for display/aria only.
  const [revertConfirm, setRevertConfirm] = useState<CVSlot | null>(null)

  // The CVs fetch drives the whole page (cvs.length === 0 renders
  // skeletons), so unlike the sibling fetches its failure needs an error
  // state + retry — swallowing to [] would mean skeletons forever.
  const [cvsError, setCvsError] = useState(false)
  const loadCvs = useCallback(() => {
    setCvsError(false)
    api.get<MasterCVFull[]>('/strategy/master-cvs').then(setCvs).catch(() => setCvsError(true))
  }, [])

  // Fetch CVs + roles + achievements once on mount. Lessons from Phase C
  // postmortem: parent owns the related-row fetches; per-slot tab switches
  // don't trigger re-fetches.
  useEffect(() => {
    loadCvs()
    api.get<RoleListItem[]>('/career-base/roles')
      .then(setRoles)
      .catch(() => setRoles([]))
      .finally(() => setRolesLoaded(true))
    api.get<Achievement[]>('/strategy/achievements/items').then(setAchievements).catch(() => setAchievements([]))
  }, [loadCvs])

  const cv = cvs.find((c) => c.variant === active)

  // When the active slot changes, hydrate the form drafts from the row.
  useEffect(() => {
    setTitleDraft(cv?.title ?? '')
    setTargetAudience(cv?.target_audience ?? '')
    setPositioningOverride(cv?.positioning_override ?? '')
    setRoleIds(cv?.role_ids ?? [])
    setAchievementIdsByRole(cv?.achievement_ids_by_role ?? {})
    setExpanded(new Set(cv?.role_ids ?? []))
    // Collapse the config panel on slot switch so a never-seen slot leads
    // with its one-line auto-selection summary (the summary only renders in
    // the collapsed header), not an already-open editor from the prior slot.
    setConfigOpen(false)
    // Re-hydrate the form drafts only on slot switch (cv?.id). Listing the
    // individual cv fields would clobber the user's in-progress edits each
    // time the row re-fetches.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cv?.id])

  const achievementsByRole: Record<string, Achievement[]> = {}
  for (const a of achievements) {
    if (a.role_id) {
      ;(achievementsByRole[a.role_id] ??= []).push(a)
    }
  }

  const toggleRole = (id: string) => {
    if (!cv) return
    // Operate on the EFFECTIVE selection so unticking a role on an
    // auto-selected (implicit-all) fresh slot promotes it to an explicit
    // list (all-but-this), rather than starting from an empty set.
    const allRoleIds = roles.map(r => r.id)
    const eff = effectiveRoleSelection(cv, roleIds, allRoleIds)
    const set = new Set(eff)
    const willDeselect = set.has(id)
    if (willDeselect) set.delete(id)
    else set.add(id)
    setRoleIds(allRoleIds.filter(r => set.has(r)))
    if (willDeselect) {
      setAchievementIdsByRole(ach => {
        const copy = { ...ach }
        delete copy[id]
        return copy
      })
    }
    setExpanded(prev => {
      const next = new Set(prev)
      if (willDeselect) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const toggleAchievement = (roleId: string, achId: string) => {
    const allLinkedIds = (achievementsByRole[roleId] ?? []).map(a => a.id)
    setAchievementIdsByRole(prev => {
      const eff = effectiveAchievementIds(prev[roleId], allLinkedIds)
      const set = new Set(eff)
      if (set.has(achId)) set.delete(achId)
      else set.add(achId)
      const next = allLinkedIds.filter(x => set.has(x))
      // Full set → store [] (implicit "all") so a newly-added achievement on
      // this role auto-includes on the next compose, matching the backend.
      return { ...prev, [roleId]: next.length === allLinkedIds.length ? [] : next }
    })
  }

  const saveConfig = async () => {
    if (!cv) return
    setSavingConfig(true)
    try {
      const next = await api.put<MasterCVFull>(`/strategy/master-cvs/${cv.variant}`, {
        title: titleDraft,
        target_audience: targetAudience || null,
        positioning_override: positioningOverride || null,
        // Persist the effective selection: a fresh slot's auto-selected "all
        // roles" becomes the stored config the next compose reads.
        role_ids: effectiveRoleSelection(cv, roleIds, roles.map(r => r.id)),
        achievement_ids_by_role: achievementIdsByRole,
      })
      setCvs(prev => prev.map(c => (c.variant === next.variant ? next : c)))
      // Sync the draft to what was persisted: a fresh slot's auto-selected
      // "all roles" is now stored, so the derived "empty = all" no longer
      // applies (the row is no longer fresh) — without this the panel would
      // show "0 roles" until a slot switch re-hydrates.
      setRoleIds(next.role_ids)
      setAchievementIdsByRole(next.achievement_ids_by_role)
      toast.success(t('strategyLibrary.masterCvs.configSaved'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.common.saveFailed'))
    } finally {
      setSavingConfig(false)
    }
  }

  const compose = async () => {
    if (!cv) return
    setComposing(true)
    try {
      // Save config first so compose reads the current draft.
      const nextRoleIds = effectiveRoleSelection(cv, roleIds, roles.map(r => r.id))
      // PR 15b: the first compose of a coach-built slot (saved empty by the
      // coach, never composed) is free on the backend, but only while the
      // slot keeps its coach provenance, and a PUT with a role/achievement
      // selection clears it. So for that slot send the selection only when
      // the user actually changed it.
      const coachFirstCompose =
        !!cv.config_source && !cv.composed_at && !(cv.content_md ?? '').trim()
      const selectionChanged =
        JSON.stringify(nextRoleIds) !== JSON.stringify(cv.role_ids) ||
        JSON.stringify(achievementIdsByRole) !== JSON.stringify(cv.achievement_ids_by_role)
      const saved = await api.put<MasterCVFull>(`/strategy/master-cvs/${cv.variant}`, {
        title: titleDraft,
        target_audience: targetAudience || null,
        positioning_override: positioningOverride || null,
        // Effective selection: fresh slot composes from all roles even though
        // the draft roleIds is still empty (auto-select "empty = all").
        ...(coachFirstCompose && !selectionChanged
          ? {}
          : { role_ids: nextRoleIds, achievement_ids_by_role: achievementIdsByRole }),
      })
      setCvs(prev => prev.map(c => (c.variant === saved.variant ? saved : c)))
      const composed = await api.post<MasterCVFull>(`/strategy/master-cvs/${cv.variant}/compose`)
      setCvs(prev => prev.map(c => (c.variant === composed.variant ? composed : c)))
      // Sync the draft to the persisted selection (see saveConfig) — the
      // slot is no longer fresh after composing, so the derived "empty = all"
      // would otherwise read as zero roles.
      setRoleIds(composed.role_ids)
      setAchievementIdsByRole(composed.achievement_ids_by_role)
      toast.success(t('strategyLibrary.masterCvs.cvComposed'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.masterCvs.composeFailed'))
    } finally {
      setComposing(false)
    }
  }

  const saveContent = async (md: string) => {
    if (!cv) return
    const next = await api.put<MasterCVFull>(`/strategy/master-cvs/${cv.variant}`, { content_md: md })
    setCvs(prev => prev.map(c => (c.variant === next.variant ? next : c)))
  }

  const togglePrimary = async () => {
    if (!cv) return
    setSavingPrimary(true)
    const endpoint = cv.is_linkedin_primary ? 'unset-linkedin-primary' : 'set-linkedin-primary'
    try {
      const next = await api.post<MasterCVFull>(`/strategy/master-cvs/${cv.variant}/${endpoint}`, {})
      // Promoting one slot demotes any sibling; refetch the full list so
      // every slot's is_linkedin_primary stays in sync in the UI.
      const fresh = await api.get<MasterCVFull[]>('/strategy/master-cvs')
      setCvs(fresh)
      if (next.is_linkedin_primary) {
        const label = next.title?.trim() || next.variant.replace('_', ' ')
        toast.success(t('strategyLibrary.masterCvs.linkedinPrimaryToast', { slot: label }))
      } else {
        toast.success(t('strategyLibrary.masterCvs.linkedinPrimaryClearedToast'))
      }
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.common.saveFailed'))
    } finally {
      setSavingPrimary(false)
    }
  }

  const clearSlot = async () => {
    if (!cv) return
    setClearing(true)
    try {
      const next = await api.post<MasterCVFull>(`/strategy/master-cvs/${cv.variant}/clear`, {})
      setCvs(prev => prev.map(c => (c.variant === next.variant ? next : c)))
      // The hydrate effect keys on cv.id, which does NOT change on clear
      // (slots are fixed rows) — reset the form drafts manually or the
      // UI keeps showing the pre-clear config over an empty row.
      setTitleDraft('')
      setTargetAudience('')
      setPositioningOverride('')
      setRoleIds([])
      setAchievementIdsByRole({})
      setExpanded(new Set())
      toast.success(t('strategyLibrary.masterCvs.clearedToast'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.common.saveFailed'))
    } finally {
      setClearing(false)
    }
  }

  if (cvsError) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription className="flex items-center justify-between gap-3">
          <span>{t('strategyLibrary.cvs.loadError')}</span>
          <Button size="sm" variant="outline" onClick={loadCvs}>
            {t('strategyLibrary.cvs.retry')}
          </Button>
        </AlertDescription>
      </Alert>
    )
  }

  // Skeleton until BOTH the CV slots and the roles fetch have settled, so the
  // "no roles" empty state below can't flash for a user who actually has roles.
  if (cvs.length === 0 || !rolesLoaded) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    )
  }

  if (!cv) return null

  // Roles fetch has settled (rolesLoaded above); an empty array now means the
  // user genuinely has no roles in their Career Base yet.
  if (roles.length === 0) {
    return (
      <EmptyState
        title={t('strategyLibrary.masterCvs.noRolesTitle')}
        description={t('strategyLibrary.masterCvs.noRolesBody')}
        action={
          <Button asChild>
            <Link to="/career-base">{t('strategyLibrary.masterCvs.noRolesCta')}</Link>
          </Button>
        }
      />
    )
  }

  // Effective ("empty = all") selection drives the summary line, the checkbox
  // checked-state, and the Compose gate — so a fresh slot reads as fully
  // selected without any state mutation on load.
  const allRoleIds = roles.map(r => r.id)
  const effectiveRoleIds = effectiveRoleSelection(cv, roleIds, allRoleIds)
  const achievementCount = effectiveRoleIds.reduce((sum, rid) => {
    const linked = (achievementsByRole[rid] ?? []).map(a => a.id)
    return sum + effectiveAchievementIds(achievementIdsByRole[rid], linked).length
  }, 0)
  const allRolesSelected = allRoleIds.length > 0 && effectiveRoleIds.length === allRoleIds.length
  const allAchievementsImplicit = effectiveRoleIds.every(
    rid => (achievementIdsByRole[rid] ?? []).length === 0,
  )
  const isAutoSelection = allRolesSelected && allAchievementsImplicit

  return (
    <div className="space-y-5">
      <div className="flex gap-2 flex-wrap">
        {CV_SLOTS.map(slot => {
          const slotCv = cvs.find(c => c.variant === slot)
          const label = slotCv?.title?.trim() || slot.replace('_', ' ')
          const empty = !slotCv?.content_md?.trim()
          const primary = !!slotCv?.is_linkedin_primary
          return (
            <Button
              key={slot}
              variant={active === slot ? 'default' : 'secondary'}
              size="sm"
              onClick={() => setActive(slot)}
              title={empty ? t('strategyLibrary.masterCvs.emptySlotTooltip') : undefined}
              className={empty ? 'italic opacity-70' : ''}
            >
              {primary && (
                <Star
                  className="h-3 w-3 fill-current"
                  aria-label={t('strategyLibrary.masterCvs.linkedinPrimaryActive')}
                />
              )}
              {label}{empty && ' ·'}
            </Button>
          )
        })}
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="slot-title" className="text-xs uppercase tracking-wide text-muted-foreground">
          {t('strategyLibrary.masterCvs.slotTitleLabel')}
        </Label>
        <Input
          id="slot-title"
          value={titleDraft}
          onChange={e => setTitleDraft(e.target.value)}
          maxLength={200}
          placeholder={t('strategyLibrary.masterCvs.slotTitlePlaceholder')}
        />
      </div>

      {/* 0138 UX: coach-built provenance banner. Non-null config_source
          means the role/audience config came from a coach save-to-library,
          not the user. Cleared server-side when the user saves a manual
          config, so the banner retires itself. */}
      {cv.config_source && cv.composed_at && (
        <Alert className="bg-accent/60 border-primary/40">
          <Sparkles className="h-4 w-4" />
          <AlertDescription>
            {t('strategyLibrary.masterCvs.coachBuiltBanner', {
              date: formatDate(cv.composed_at),
            })}
          </AlertDescription>
        </Alert>
      )}

      {/* Configuration ("power mode"): collapsed by default with a one-line
          summary of the auto-selection. Expanding reveals the role +
          achievement editor and the audience/positioning overrides — the
          composed CV below stays the primary content. Mirrors the Tailor
          page's role-placement disclosure. */}
      <div className="rounded-md border border-hairline bg-card">
        <button
          type="button"
          onClick={() => setConfigOpen(o => !o)}
          aria-expanded={configOpen}
          className="w-full flex items-center gap-2 px-3 py-2.5 text-left hover:bg-accent/40 transition-colors rounded-md"
        >
          {configOpen ? (
            <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" />
          ) : (
            <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
          )}
          <span className="text-sm font-medium text-foreground">
            {t('strategyLibrary.masterCvs.configPanelTitle')}
          </span>
          <span className="text-xs text-muted-foreground truncate">
            {isAutoSelection
              ? t('strategyLibrary.masterCvs.configSummaryAuto', {
                  roles: allRoleIds.length,
                  achievements: achievementCount,
                })
              : t('strategyLibrary.masterCvs.configSummaryCustom', {
                  selected: effectiveRoleIds.length,
                  total: allRoleIds.length,
                  achievements: achievementCount,
                })}
          </span>
          {!isAutoSelection && (
            <Badge variant="secondary" className="ml-auto text-xs shrink-0">
              {t('strategyLibrary.masterCvs.customizedBadge')}
            </Badge>
          )}
        </button>

        {configOpen && (
          <div className="border-t border-hairline p-3 space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="target-audience">
                {t('strategyLibrary.masterCvs.targetAudienceLabel')}{' '}
                <span className="text-xs text-muted-foreground">
                  {t('strategyLibrary.masterCvs.targetAudienceHelp')}
                </span>
              </Label>
              <Input
                id="target-audience"
                value={targetAudience}
                onChange={e => setTargetAudience(e.target.value)}
                maxLength={500}
                placeholder={t('strategyLibrary.masterCvs.targetAudiencePlaceholder')}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="positioning-override">
                {t('strategyLibrary.masterCvs.positioningOverrideLabel')}{' '}
                <span className="text-xs text-muted-foreground">
                  {t('strategyLibrary.masterCvs.positioningOverrideHelp')}
                </span>
              </Label>
              <Textarea
                id="positioning-override"
                value={positioningOverride}
                onChange={e => setPositioningOverride(e.target.value)}
                rows={3}
                maxLength={4000}
                placeholder={t('strategyLibrary.masterCvs.positioningOverridePlaceholder')}
              />
            </div>

            <div className="space-y-2">
              <Label>
                {t('strategyLibrary.masterCvs.rolesToInclude')}{' '}
                {/* 0138 UX: the selection configures the NEXT Recompose; it
                    does not edit the already-composed CV text below. */}
                <span className="text-xs text-muted-foreground font-normal">
                  {t('strategyLibrary.masterCvs.rolesToIncludeHelp')}
                </span>
                {cv.config_source === 'coach_fallback' && (
                  <Badge
                    variant="secondary"
                    className="ml-2 align-middle"
                    title={t('strategyLibrary.masterCvs.fallbackBadgeTooltip')}
                  >
                    {t('strategyLibrary.masterCvs.fallbackBadge')}
                  </Badge>
                )}
              </Label>

              {/* When every role has been deselected there is nothing to
                  compose — nudge the coach (or re-tick a role above). */}
              {effectiveRoleIds.length === 0 && roles.length > 0 && (
                <Alert className="bg-accent/60 border-primary/40">
                  <Sparkles className="h-4 w-4" />
                  <AlertDescription className="flex items-center justify-between gap-3">
                    <span>{t('strategyLibrary.masterCvs.askCoachToConfigure')}</span>
                    <Button asChild size="sm">
                      <Link to="/coach?hint=cv_configure">{t('strategyLibrary.masterCvs.askCoachCta')}</Link>
                    </Button>
                  </AlertDescription>
                </Alert>
              )}

              {roles.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  {t('strategyLibrary.masterCvs.noRolesYet')}{' '}
                  <Link to="/career-base" className="underline text-primary">{t('strategyLibrary.masterCvs.addRoleLink')}</Link>
                </p>
              ) : (
                <div className="space-y-2">
                  {roles.map(r => {
                    const selected = effectiveRoleIds.includes(r.id)
                    const linkedAchievements = achievementsByRole[r.id] ?? []
                    const selectedAchievements = effectiveAchievementIds(
                      achievementIdsByRole[r.id],
                      linkedAchievements.map(a => a.id),
                    )
                    const showPanel = selected && expanded.has(r.id)
                    return (
                      <div key={r.id} className="border border-hairline rounded-md">
                        <label className="flex items-center gap-2 p-3 cursor-pointer hover:bg-accent/50">
                          <input
                            type="checkbox"
                            checked={selected}
                            onChange={() => toggleRole(r.id)}
                            className="h-5 w-5 accent-primary"
                          />
                          <span className="font-medium text-sm text-foreground">{r.title}</span>
                          <span className="text-xs text-muted-foreground">
                            {t('strategyLibrary.masterCvs.atCompany', { company: r.company })}
                          </span>
                          {selected && linkedAchievements.length > 0 && (
                            <span className="ml-auto text-xs text-muted-foreground">
                              {t('strategyLibrary.masterCvs.achievementsCount', {
                                selected: selectedAchievements.length,
                                total: linkedAchievements.length,
                              })}
                            </span>
                          )}
                        </label>
                        {showPanel && (
                          <div className="border-t border-hairline p-3 bg-muted/30 space-y-1.5">
                            {linkedAchievements.length === 0 ? (
                              <p className="text-xs text-muted-foreground">
                                {t('strategyLibrary.masterCvs.noLinkedAchievements')}{' '}
                                <Link to="/strategy?tab=achievements" className="underline text-primary">
                                  {t('strategyLibrary.masterCvs.addAchievement')} →
                                </Link>
                              </p>
                            ) : (
                              linkedAchievements.map(a => (
                                <label
                                  key={a.id}
                                  className="flex items-start gap-2 cursor-pointer text-sm"
                                >
                                  <input
                                    type="checkbox"
                                    checked={selectedAchievements.includes(a.id)}
                                    onChange={() => toggleAchievement(r.id, a.id)}
                                    className="h-5 w-5 mt-0.5 accent-primary"
                                  />
                                  <span className="flex-1">
                                    <span className="text-foreground">{a.title}</span>
                                    {a.metric && (
                                      <span className="text-xs text-muted-foreground italic block">
                                        {a.metric}
                                      </span>
                                    )}
                                  </span>
                                </label>
                              ))
                            )}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Primary action row — Compose is the prominent action; the rest are
          quieter. Sits directly above the composed CV (the page's focus). */}
      <div className="flex items-center justify-end gap-2 pt-1 flex-wrap">
        {/* Clear slot: full row reset via POST /clear (content + config +
            provenance + primary demote). Destructive — confirm dialog. */}
        <Button
          variant="ghost"
          size="sm"
          onClick={() => setClearConfirm(true)}
          disabled={clearing || savingConfig || composing || savingPrimary}
          className="mr-auto text-destructive hover:text-destructive"
        >
          {clearing && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <Trash2 className="h-3.5 w-3.5" />
          {t('strategyLibrary.masterCvs.clearSlot')}
        </Button>
        {/* LinkedIn primary toggle. Promote demotes any current primary
            atomically server-side. Disabled on uncomposed slots — the
            LinkedIn generator falls back to all-slots when content_md is
            empty, making the "Generated from <slot>" banner misleading. */}
        <Button
          variant="outline"
          size="sm"
          aria-pressed={!!cv.is_linkedin_primary}
          className={cn(cv.is_linkedin_primary && 'border-primary/60 bg-accent text-accent-foreground')}
          onClick={togglePrimary}
          disabled={
            savingPrimary ||
            savingConfig ||
            composing ||
            (!cv.is_linkedin_primary && !cv.content_md?.trim())
          }
          title={
            !cv.is_linkedin_primary && !cv.content_md?.trim()
              ? t('strategyLibrary.masterCvs.linkedinPrimaryNeedsContent')
              : undefined
          }
        >
          {savingPrimary && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <Star className={cn('h-3.5 w-3.5', cv.is_linkedin_primary && 'fill-current')} />
          {cv.is_linkedin_primary
            ? t('strategyLibrary.masterCvs.linkedinPrimaryActive')
            : t('strategyLibrary.masterCvs.makeLinkedInPrimary')}
        </Button>
        <Button variant="outline" size="sm" onClick={saveConfig} disabled={savingConfig || composing}>
          {savingConfig && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {t('strategyLibrary.masterCvs.saveConfig')}
        </Button>
        <Button
          onClick={compose}
          disabled={composing || savingConfig || effectiveRoleIds.length === 0}
          title={effectiveRoleIds.length === 0 ? t('strategyLibrary.masterCvs.composeNeedsRoles') : undefined}
        >
          {composing && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {cv.content_md ? t('strategyLibrary.masterCvs.recomposeCv') : t('strategyLibrary.masterCvs.composeCv')}
        </Button>
      </div>

      <div>
        <Label className="text-xs uppercase tracking-wide text-muted-foreground mb-1.5 block">
          {t('strategyLibrary.masterCvs.generatedCvLabel')}
        </Label>

        {/* T2a-fe: staleness banner when the configuration has changed
            since the last compose. Hidden when content_md is empty
            (never-composed slots can't be stale). */}
        {cv.is_stale && cv.content_md?.trim() && (
          <Alert className="mb-3 border-attention/30 border-l-4 border-l-attention bg-attention-tint [&>svg]:text-attention">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>{t('strategyLibrary.masterCvs.staleBanner')}</AlertDescription>
          </Alert>
        )}

        {cv.content_md?.trim() ? (
          editingSlot === cv.variant ? (
            <div className="space-y-2">
              <div className="flex justify-end">
                <Button variant="outline" size="sm" onClick={() => setEditingSlot(null)}>
                  {t('strategyLibrary.masterCvs.doneEditing')}
                </Button>
              </div>
              <TipTapField value={cv.content_md} onSave={saveContent} minHeight="500px" />
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex justify-end gap-2">
                {effectiveRoleIds.length > 0 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setRevertConfirm(cv.variant)}
                    className="text-muted-foreground"
                  >
                    {t('strategyLibrary.masterCvs.revert')}
                  </Button>
                )}
                <Button variant="outline" size="sm" onClick={() => setEditingSlot(cv.variant)}>
                  <Pencil className="h-3.5 w-3.5" />
                  {t('strategyLibrary.masterCvs.editAdvanced')}
                </Button>
              </div>
              {!hasMarkdownHeadings(cv.content_md) && (
                <Alert className="bg-accent/60 border-primary/40">
                  <Sparkles className="h-4 w-4" />
                  <AlertDescription className="flex items-center justify-between gap-3">
                    <span className="text-sm">{t('strategyLibrary.masterCvs.olderFormatNudge')}</span>
                    <Button size="sm" variant="outline" onClick={compose} disabled={composing}>
                      {composing && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      {t('strategyLibrary.masterCvs.recompose')}
                    </Button>
                  </AlertDescription>
                </Alert>
              )}
              <div className="rounded-md bg-muted/30 p-4 sm:p-6">
                <CvPreview value={cv.content_md} />
              </div>
            </div>
          )
        ) : (
          <div className="border-2 border-dashed border-hairline rounded-lg p-10 text-center text-sm text-muted-foreground">
            {t('strategyLibrary.masterCvs.notComposedYet')}
          </div>
        )}
      </div>

      {/* T1c: revert confirm dialog. Revert = re-run compose against the
          saved configuration (role_ids, achievement_ids_by_role, etc.).
          No snapshot column — equivalent output modulo LLM nondeterminism,
          which is acceptable for an explicit revert action. */}
      <AlertDialog open={revertConfirm !== null} onOpenChange={(open) => { if (!open) setRevertConfirm(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('strategyLibrary.masterCvs.revertConfirmTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('strategyLibrary.masterCvs.revertConfirmBody')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => { setRevertConfirm(null); compose() }}
            >
              {t('strategyLibrary.masterCvs.revert')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Clear-slot confirm. Destructive: resets content, title, role/
          achievement config, audience, override, provenance, and demotes
          the LinkedIn primary — back to the seeded empty slot. */}
      <AlertDialog open={clearConfirm} onOpenChange={setClearConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('strategyLibrary.masterCvs.clearConfirmTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('strategyLibrary.masterCvs.clearConfirmBody')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => { setClearConfirm(false); void clearSlot() }}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              {t('strategyLibrary.masterCvs.clearSlot')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function AchievementsTab() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const filterRoleId = searchParams.get('roleId')
  const filterRoleTitle = searchParams.get('role')
  const [items, setItems] = useState<Achievement[] | null>(null)
  const [legacyDoc, setLegacyDoc] = useState<Achievements | null>(null)
  const [roles, setRoles] = useState<RoleOption[]>([])
  const [extracting, setExtracting] = useState(false)
  const [hasBeenExtracted, setHasBeenExtracted] = useState(false)
  const [editing, setEditing] = useState<Achievement | null | undefined>(undefined)
  const [pendingDelete, setPendingDelete] = useState<Achievement | null>(null)

  const clearRoleFilter = () => {
    const next = new URLSearchParams(searchParams)
    next.delete('roleId')
    next.delete('role')
    setSearchParams(next, { replace: true })
  }

  const filteredItems = useMemo(() => {
    if (!items) return null
    return filterRoleId ? items.filter(i => i.role_id === filterRoleId) : items
  }, [items, filterRoleId])

  useEffect(() => {
    api.get<Achievement[]>('/strategy/achievements/items').then(setItems).catch(() => setItems([]))
    api.get<Achievements>('/strategy/achievements').then(setLegacyDoc).catch(e => {
      // Surface unexpected failures so a transient 502 doesn't silently hide
      // the migration banner for a user who actually has legacy content.
      if (e instanceof ApiError && e.status !== 404) {
        toast.error(t('strategyLibrary.achievements.legacyCheckFailed', { error: e.message }))
      }
    })
    // Roles are fetched once per tab mount and passed into the modal as a
    // prop — opening the modal N times must not trigger N identical fetches.
    api
      .get<RoleOption[]>('/career-base/roles')
      .then(setRoles)
      .catch(() => setRoles([]))
  }, [t])

  const runExtraction = async () => {
    setExtracting(true)
    try {
      const res = await api.post<{ created: number; skipped: number }>(
        '/strategy/achievements/items/extract-from-markdown',
      )
      const fresh = await api.get<Achievement[]>('/strategy/achievements/items')
      setItems(fresh)
      setHasBeenExtracted(true)
      const suffix = res.skipped > 0
        ? t('strategyLibrary.achievements.reformatSkippedSuffix', { count: res.skipped })
        : ''
      toast.success(
        t('strategyLibrary.achievements.reformatToast', { count: res.created, suffix }),
      )
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.achievements.reformatFailed'))
    } finally {
      setExtracting(false)
    }
  }

  const handleSaved = (saved: Achievement) => {
    setItems(prev => {
      if (!prev) return [saved]
      const idx = prev.findIndex(i => i.id === saved.id)
      if (idx === -1) return [saved, ...prev]
      const next = [...prev]
      next[idx] = saved
      return next
    })
    setEditing(undefined)
    toast.success(t('strategyLibrary.achievements.saved'))
  }

  const confirmDelete = async () => {
    const item = pendingDelete
    if (!item) return
    setPendingDelete(null)
    try {
      await api.delete(`/strategy/achievements/items/${item.id}`)
      setItems(prev => (prev ? prev.filter(i => i.id !== item.id) : prev))
      toast.success(t('strategyLibrary.achievements.deleted'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.achievements.deleteFailed'))
    }
  }

  const helpWithNumber = (item: Achievement) => {
    const role = roles.find(r => r.id === item.role_id)
    const state: CareerBaseLocationState = {
      helpWithNumber: { title: item.title, roleTitle: role?.title, company: role?.company },
    }
    navigate('/career-base', { state })
  }

  const dismissMetric = async (item: Achievement) => {
    try {
      const saved = await api.post<Achievement>(
        `/strategy/achievements/items/${item.id}/dismiss-metric`,
      )
      setItems(prev => (prev ? prev.map(i => (i.id === saved.id ? saved : i)) : prev))
      toast.success(t('strategyLibrary.achievements.metricDismissed'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.achievements.dismissFailed'))
    }
  }

  if (items === null) {
    return (
      <div className="space-y-3">
        {[1, 2, 3].map(i => <Skeleton key={i} className="h-24 w-full" />)}
      </div>
    )
  }

  const hasLegacyContent = !!legacyDoc?.content_md?.trim()
  const showMigration = items.length === 0 && hasLegacyContent && !hasBeenExtracted

  const display = filteredItems ?? []
  const missingNumberCount = display.filter(i => i.needs_metric).length

  return (
    <div className="space-y-4">
      {showMigration && (
        <Alert className="bg-accent/60 border-primary/40">
          <Sparkles className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between gap-4">
            <span>{t('strategyLibrary.achievements.migrationBanner')}</span>
            <Button onClick={runExtraction} disabled={extracting} size="sm">
              {extracting ? t('strategyLibrary.achievements.reformatting') : t('strategyLibrary.achievements.reformatBtn')}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* T1d outbound: when arriving from a role card with ?roleId=... */}
      {filterRoleId && (
        <Alert className="bg-accent/60 border-primary/40">
          <AlertDescription className="flex items-center justify-between gap-3">
            <span className="text-sm">
              {t('strategyLibrary.achievements.filteredBy', { role: filterRoleTitle ?? '' })}
            </span>
            <Button variant="ghost" size="sm" onClick={clearRoleFilter} className="h-7">
              <X className="h-3.5 w-3.5" />
              {t('strategyLibrary.achievements.clearFilter')}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <p className="text-sm text-muted-foreground">
            {display.length === 0
              ? t('strategyLibrary.achievements.noneYet')
              : t('strategyLibrary.achievements.count', { count: display.length })}
          </p>
          {missingNumberCount > 0 && (
            <Badge variant="secondary" className="text-[11px] font-normal">
              {t('strategyLibrary.achievements.missingNumberCount', { count: missingNumberCount })}
            </Badge>
          )}
        </div>
        <Button size="sm" onClick={() => setEditing(null)}>
          <Plus className="h-4 w-4" /> {t('strategyLibrary.achievements.addAchievement')}
        </Button>
      </div>

      {items.length === 0 && !showMigration && (
        <div className="border-2 border-dashed border-hairline rounded-lg p-10 text-center text-sm text-muted-foreground">
          {t('strategyLibrary.achievements.emptyPrefix')}
          <Link to="/coach" className="underline text-primary">
            {t('strategyLibrary.achievements.coachLink')}
          </Link>
          {t('strategyLibrary.achievements.emptySuffix')}
        </div>
      )}

      <div className="grid gap-3 md:grid-cols-2">
        {display.map(item => (
          <AchievementCard
            key={item.id}
            item={item}
            onEdit={() => setEditing(item)}
            onDelete={() => setPendingDelete(item)}
            onDismissMetric={() => dismissMetric(item)}
            onHelpWithNumber={() => helpWithNumber(item)}
          />
        ))}
      </div>

      {editing !== undefined && (
        <AchievementEditModal
          initial={editing ?? undefined}
          roles={roles}
          onClose={() => setEditing(undefined)}
          onSaved={handleSaved}
        />
      )}

      <AlertDialog open={pendingDelete !== null} onOpenChange={(open) => { if (!open) setPendingDelete(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('common.delete')}</AlertDialogTitle>
            <AlertDialogDescription>
              {pendingDelete ? t('strategyLibrary.achievements.deleteConfirm', { title: pendingDelete.title }) : ''}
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
    </div>
  )
}

function AchievementCard({
  item,
  onEdit,
  onDelete,
  onDismissMetric,
  onHelpWithNumber,
}: {
  item: Achievement
  onEdit: () => void
  onDelete: () => void
  onDismissMetric: () => void
  onHelpWithNumber: () => void
}) {
  const { t } = useTranslation()
  return (
    <div className="group border border-hairline rounded-lg p-4 hover:border-primary/40 transition-colors shadow-xs">
      <div className="flex items-start justify-between gap-2">
        <h3 className="font-semibold text-foreground text-sm">{item.title}</h3>
        <div className="flex items-center gap-0.5 text-muted-foreground md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity shrink-0">
          <Button variant="ghost" size="icon" onClick={onEdit} aria-label={t('achievementEditModal.titleEdit')}>
            <Pencil className="h-3.5 w-3.5" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            onClick={onDelete}
            aria-label={t('achievementEditModal.deleteAria')}
            className="text-muted-foreground hover:text-destructive hover:bg-destructive/10"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
      {item.metric && (
        <p className="text-xs text-foreground mt-1 italic">{item.metric}</p>
      )}
      {item.needs_metric && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-1.5">
          <button
            type="button"
            onClick={onEdit}
            className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
          >
            <Plus className="h-3 w-3" />
            {t('strategyLibrary.achievements.needsMetricBadge')}
          </button>
          <button
            type="button"
            onClick={onHelpWithNumber}
            className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
          >
            <MessageCircle className="h-3 w-3" />
            {t('floatingCoach.helpWithNumber')}
          </button>
          <button
            type="button"
            onClick={onDismissMetric}
            className="text-[11px] text-muted-foreground hover:underline"
          >
            {t('strategyLibrary.achievements.dismissMetric')}
          </button>
        </div>
      )}
      {item.context && (
        <p className="text-xs text-muted-foreground mt-2 line-clamp-3">{item.context}</p>
      )}
      {item.skills.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-2">
          {item.skills.map(s => (
            <Badge key={s} variant="secondary" className="text-[10px] py-0">
              {s}
            </Badge>
          ))}
        </div>
      )}
      {item.role_id && (
        <Link
          to={`/career-base?roleId=${item.role_id}`}
          className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline mt-2"
        >
          <ExternalLink className="h-3 w-3" />
          {t('strategyLibrary.achievements.viewInRole')}
        </Link>
      )}
    </div>
  )
}

function PositioningTab() {
  const { t } = useTranslation()
  const [doc, setDoc] = useState<Positioning | null>(null)
  const [isEditing, setIsEditing] = useState(false)
  // T2b: coach draft modal state. `null` = closed.
  const [coachDraft, setCoachDraft] = useState<string | null>(null)
  const [loadingDraft, setLoadingDraft] = useState(false)
  useEffect(() => { api.get<Positioning>('/strategy/positioning').then(setDoc) }, [])

  const save = async (md: string) => {
    const next = await api.put<Positioning>('/strategy/positioning', { content_md: md })
    setDoc(next)
  }

  const fetchCoachDraft = async () => {
    setLoadingDraft(true)
    try {
      const resp = await api.get<LatestSynthesisResponse>(
        '/coach/sessions/latest-closed-synthesis',
      )
      const md = resp.synthesis?.positioning_md?.trim()
      if (!md) {
        toast.error(t('strategyLibrary.positioning.draftEmpty'))
        return
      }
      setCoachDraft(md)
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {
        toast.error(t('strategyLibrary.positioning.draftEmpty'))
      } else {
        toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.positioning.coachDraftFailed'))
      }
    } finally {
      setLoadingDraft(false)
    }
  }

  const applyDraft = async (mode: 'replace' | 'append') => {
    if (!coachDraft || !doc) return
    const next =
      mode === 'replace'
        ? coachDraft
        : (doc.content_md.trim() ? `${doc.content_md}\n\n---\n\n${coachDraft}` : coachDraft)
    await save(next)
    setCoachDraft(null)
    setIsEditing(true) // surface the result in editable form for further tweaks
    toast.success(t('strategyLibrary.positioning.draftApplied'))
  }

  if (!doc) return <Skeleton className="h-80 w-full" />

  const hasContent = !!doc.content_md?.trim()

  return (
    <>
      {!hasContent && !isEditing && (
        <p className="text-sm text-muted-foreground mb-3">
          {t('strategyLibrary.positioning.emptyPrefix')}
          <Link to="/coach" className="underline">{t('strategyLibrary.positioning.coachLink')}</Link>
          {t('strategyLibrary.positioning.emptySuffix')}
        </p>
      )}

      <div className="flex items-center justify-end gap-2 mb-2">
        <Button
          variant="outline"
          size="sm"
          onClick={fetchCoachDraft}
          disabled={loadingDraft}
        >
          {loadingDraft && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <Sparkles className="h-3.5 w-3.5" />
          {t('strategyLibrary.positioning.draftFromCoach')}
        </Button>
        {isEditing ? (
          <Button variant="outline" size="sm" onClick={() => setIsEditing(false)}>
            {t('strategyLibrary.positioning.doneEditing')}
          </Button>
        ) : (
          <Button variant="outline" size="sm" onClick={() => setIsEditing(true)}>
            <Pencil className="h-3.5 w-3.5" />
            {t('strategyLibrary.positioning.edit')}
          </Button>
        )}
      </div>

      {isEditing ? (
        <PositioningSectionedEditor value={doc.content_md} onSave={save} />
      ) : hasContent ? (
        <div className="border border-hairline rounded-md p-4 bg-background shadow-xs">
          <MarkdownView value={doc.content_md} />
        </div>
      ) : (
        <div className="border-2 border-dashed border-hairline rounded-lg p-10 text-center text-sm text-muted-foreground">
          {t('strategyLibrary.positioning.placeholder')}
        </div>
      )}

      {/* T2b draft modal */}
      <Dialog open={coachDraft !== null} onOpenChange={(open) => { if (!open) setCoachDraft(null) }}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>{t('strategyLibrary.positioning.draftModalTitle')}</DialogTitle>
            <DialogDescription>
              {t('strategyLibrary.positioning.draftModalBody')}
            </DialogDescription>
          </DialogHeader>
          <div className="max-h-80 overflow-y-auto border border-hairline rounded-md p-3 bg-muted/30">
            {coachDraft && <MarkdownView value={coachDraft} />}
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setCoachDraft(null)}>{t('common.cancel')}</Button>
            <Button variant="outline" onClick={() => applyDraft('append')}>
              {t('strategyLibrary.positioning.draftAppend')}
            </Button>
            <Button onClick={() => applyDraft('replace')}>
              {t('strategyLibrary.positioning.draftReplace')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

type LinkedInProfileData = {
  headline: string
  about: string | null
  top_skills: string[]
  featured_md: string | null
  // Server default for the "say what I'm looking for" toggle: off when the
  // user has a current role, because the About is public.
  looking_for_default?: boolean
}

function LinkedInTab() {
  const { t } = useTranslation()
  const [profile, setProfile] = useState<LinkedInProfileData | null>(null)
  const [legacyDoc, setLegacyDoc] = useState<LinkedIn | null>(null)
  const [primarySlot, setPrimarySlot] = useState<MasterCV | null>(null)
  const [headline, setHeadline] = useState('')
  const [about, setAbout] = useState('')
  const [skillsInput, setSkillsInput] = useState('')
  const [featured, setFeatured] = useState('')
  const [generating, setGenerating] = useState(false)
  // null until the user flips it, so the server default applies.
  const [lookingFor, setLookingFor] = useState<boolean | null>(null)
  const [extracting, setExtracting] = useState(false)
  const [hasBeenExtracted, setHasBeenExtracted] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api
      .get<LinkedInProfileData>('/strategy/linkedin/profile')
      .then(p => {
        setProfile(p)
        setHeadline(p.headline)
        setAbout(p.about ?? '')
        setSkillsInput(p.top_skills.join(', '))
        setFeatured(p.featured_md ?? '')
      })
      .catch(e => {
        // Surface real failures so the user isn't stuck on a permanent
        // skeleton with no signal. 401/502 here means the form will never
        // load — the toast tells them to refresh / log back in.
        toast.error(
          t('strategyLibrary.linkedin.loadProfileFailed', {
            error: e instanceof ApiError ? e.message : t('common.error'),
          }),
        )
      })
    api.get<LinkedIn>('/strategy/linkedin').then(setLegacyDoc).catch(e => {
      if (e instanceof ApiError && e.status !== 404) {
        toast.error(t('strategyLibrary.linkedin.loadLegacyFailed', { error: e.message }))
      }
    })
    // Audit Tier 3 #2: fetch all master CV slots to find the primary
    // (the row with is_linkedin_primary=TRUE). Pure read for the source
    // banner — actual management lives in the CVs tab. Surface a toast
    // on failure rather than silently leaving the banner in the "no
    // primary set" state — matches the legacyDoc fetch pattern above
    // so a 401/500 isn't mis-read as a content-state.
    api
      .get<MasterCV[]>('/strategy/master-cvs')
      .then(rows => setPrimarySlot(rows.find(r => r.is_linkedin_primary) ?? null))
      .catch(e => {
        setPrimarySlot(null)
        if (e instanceof ApiError && e.status !== 404) {
          toast.error(t('strategyLibrary.linkedin.loadPrimaryFailed', { error: e.message }))
        }
      })
  }, [t])

  const applyResult = (p: LinkedInProfileData) => {
    setProfile(p)
    setHeadline(p.headline)
    setAbout(p.about ?? '')
    setSkillsInput(p.top_skills.join(', '))
    setFeatured(p.featured_md ?? '')
  }

  const save = async () => {
    setSaving(true)
    try {
      const next = await api.put<LinkedInProfileData>('/strategy/linkedin/profile', {
        headline,
        about: about.trim() || null,
        top_skills: skillsInput
          .split(',')
          .map(s => s.trim())
          .filter(Boolean)
          .slice(0, 20),
        featured_md: featured.trim() || null,
      })
      applyResult(next)
      toast.success(t('strategyLibrary.linkedin.saved'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.common.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  const generate = async () => {
    setGenerating(true)
    try {
      const next = await api.post<LinkedInProfileData>('/strategy/linkedin/profile/generate', {
        include_looking_for: lookingFor ?? profile?.looking_for_default ?? false,
      })
      applyResult(next)
      toast.success(t('strategyLibrary.linkedin.generated'))
    } catch (e) {
      toast.error(
        e instanceof ApiError
          ? e.message
          : t('strategyLibrary.linkedin.generationFailed'),
      )
    } finally {
      setGenerating(false)
    }
  }

  const runExtraction = async () => {
    setExtracting(true)
    try {
      const res = await api.post<{ extracted: boolean }>(
        '/strategy/linkedin/profile/extract-from-markdown',
      )
      const fresh = await api.get<LinkedInProfileData>('/strategy/linkedin/profile')
      applyResult(fresh)
      setHasBeenExtracted(true)
      toast.success(
        res.extracted
          ? t('strategyLibrary.linkedin.reformatToastExtracted')
          : t('strategyLibrary.linkedin.reformatToastNothing'),
      )
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('strategyLibrary.linkedin.reformatFailed'))
    } finally {
      setExtracting(false)
    }
  }

  if (!profile) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-4 w-3/4" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-10 w-32 ml-auto" />
      </div>
    )
  }

  const hasLegacy = !!legacyDoc?.content_md?.trim()
  const profileEmpty =
    !profile.headline && !profile.about && profile.top_skills.length === 0 && !profile.featured_md
  const showMigration = profileEmpty && hasLegacy && !hasBeenExtracted

  return (
    <div className="space-y-5">
      {showMigration && (
        <Alert className="bg-accent/60 border-primary/40">
          <Sparkles className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between gap-4">
            <span>{t('strategyLibrary.linkedin.migrationBanner')}</span>
            <Button onClick={runExtraction} disabled={extracting} size="sm">
              {extracting ? t('strategyLibrary.linkedin.reformatting') : t('strategyLibrary.linkedin.reformatBtn')}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* Audit Tier 3 #2: source banner showing which CV slot drives the
          framing (or nudging the user to pick one). Read-only — primary
          management lives in the CVs tab. */}
      {primarySlot ? (
        <Alert className="bg-accent/60 border-primary/40">
          <Star className="h-4 w-4 fill-current" />
          <AlertDescription className="flex items-center justify-between gap-3">
            <span className="text-sm">
              {t('strategyLibrary.linkedin.generatedFromSlot', {
                slot: primarySlot.title?.trim() || primarySlot.variant.replace('_', ' '),
              })}
            </span>
            <Link to="/strategy?tab=cvs" className="text-sm text-primary underline">
              {t('strategyLibrary.linkedin.changePrimaryLink')}
            </Link>
          </AlertDescription>
        </Alert>
      ) : (
        <Alert className="bg-accent/60 border-primary/40">
          <Star className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between gap-3">
            <span className="text-sm">{t('strategyLibrary.linkedin.noPrimarySetBanner')}</span>
            <Button asChild size="sm">
              <Link to="/strategy?tab=cvs">{t('strategyLibrary.linkedin.pickPrimaryCta')}</Link>
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-muted-foreground">{t('strategyLibrary.linkedin.intro')}</p>
        <Button onClick={generate} disabled={generating} variant="outline" className="shrink-0">
          {generating
            ? t('common.generating')
            : profile.headline
            ? t('common.regenerate')
            : t('common.generate')}
        </Button>
      </div>

      <div className="flex items-start gap-3">
        <Switch
          id="li-looking-for"
          checked={lookingFor ?? profile.looking_for_default ?? false}
          onCheckedChange={setLookingFor}
        />
        <div className="space-y-0.5">
          <Label htmlFor="li-looking-for">{t('strategyLibrary.linkedin.lookingForLabel')}</Label>
          <p className="text-xs text-muted-foreground">{t('strategyLibrary.linkedin.lookingForHint')}</p>
        </div>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-headline">
          {t('strategyLibrary.linkedin.headline')} <span className="text-xs text-muted-foreground">({headline.length} / 220)</span>
        </Label>
        <Input
          id="li-headline"
          value={headline}
          onChange={e => setHeadline(e.target.value)}
          maxLength={220}
          placeholder={t('strategyLibrary.linkedin.headlinePlaceholder')}
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-about">
          {t('strategyLibrary.linkedin.about')} <span className="text-xs text-muted-foreground">({about.length} / 2600)</span>
        </Label>
        <Textarea
          id="li-about"
          value={about}
          onChange={e => setAbout(e.target.value)}
          rows={10}
          maxLength={2600}
          placeholder={t('strategyLibrary.linkedin.aboutPlaceholder')}
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-skills">{t('strategyLibrary.linkedin.topSkillsLabel')}</Label>
        <Input
          id="li-skills"
          value={skillsInput}
          onChange={e => setSkillsInput(e.target.value)}
          placeholder={t('strategyLibrary.linkedin.topSkillsPlaceholder')}
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-featured">{t('strategyLibrary.linkedin.featuredLabel')}</Label>
        <Textarea
          id="li-featured"
          value={featured}
          onChange={e => setFeatured(e.target.value)}
          rows={5}
          maxLength={8000}
          placeholder={t('strategyLibrary.linkedin.featuredPlaceholder')}
          className="font-mono text-sm"
        />
      </div>

      <div className="border border-hairline rounded-lg p-4 bg-muted/30">
        <p className="text-xs text-muted-foreground mb-2">
          {t('strategyLibrary.linkedin.experienceNote')}{' '}
          <Link to="/career-base" className="underline text-primary">{t('strategyLibrary.linkedin.editRolesLink')}</Link>
        </p>
      </div>

      <div className="flex justify-end">
        <Button onClick={save} disabled={saving}>
          {saving ? t('strategyLibrary.linkedin.saving') : t('strategyLibrary.linkedin.save')}
        </Button>
      </div>
    </div>
  )
}

// ──────────────────────────────────────────────────────────────────────────
// Career Direction Brief tab (migration 0065)
// ──────────────────────────────────────────────────────────────────────────

type BriefOut = {
  content_md: string
  composed_at: string | null
  has_pdf: boolean
  is_stale: boolean
}

// Four states. `undefined` = still loading; `null` = loaded, no brief
// yet (CTA); object = has a brief; `'error'` = fetch failed (retry).
// Distinguishing the network-error case from the empty-CTA case is
// load-bearing: collapsing them would hide an existing composed brief
// behind a Compose button on transient 503s.
type BriefTabState = BriefOut | null | undefined | 'error'

function BriefTab() {
  const { t } = useTranslation()
  const [brief, setBrief] = useState<BriefTabState>(undefined)
  const [composing, setComposing] = useState(false)

  const fetchBrief = useCallback(() => {
    setBrief(undefined)
    api
      .get<BriefOut | null>('/strategy/career-brief')
      .then((data) => setBrief(data))
      .catch(() => setBrief('error'))
  }, [])

  useEffect(() => {
    fetchBrief()
  }, [fetchBrief])

  const compose = async () => {
    setComposing(true)
    try {
      const next = await api.post<BriefOut>('/strategy/career-brief/compose', {})
      setBrief(next)
      toast.success(t('strategyLibrary.brief.composeSuccess'))
    } catch (e) {
      const message =
        e instanceof ApiError ? e.message : t('strategyLibrary.brief.composeFailed')
      toast.error(message)
    } finally {
      setComposing(false)
    }
  }

  // PDF download goes through a regular link with `download` attribute
  // rather than fetch — the backend serves the artefact (a presigned R2
  // redirect in prod, a byte stream locally) with Content-Disposition and
  // the browser handles the save dialog natively. The <a download> is a
  // top-level GET navigation, so the SameSite=lax cookie rides it even when
  // `BASE` points at the cross-origin API (api.clarumen.com) — same
  // registrable domain. `BASE` is shared with the rest of the client so a
  // prefix change updates this anchor too.
  const pdfHref = `${BASE}/strategy/career-brief/pdf`

  if (brief === undefined) {
    return <Skeleton className="h-80 w-full" />
  }

  if (brief === 'error') {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription className="flex items-center justify-between gap-3">
          <span>{t('strategyLibrary.brief.loadError')}</span>
          <Button size="sm" variant="outline" onClick={fetchBrief}>
            {t('strategyLibrary.brief.retry')}
          </Button>
        </AlertDescription>
      </Alert>
    )
  }

  if (brief === null) {
    // No brief composed yet — empty-state CTA.
    return (
      <Card>
        <CardHeader>
          <CardTitle>{t('strategyLibrary.brief.emptyTitle')}</CardTitle>
          <CardDescription>{t('strategyLibrary.brief.emptyDescription')}</CardDescription>
        </CardHeader>
        <CardContent>
          <Button onClick={compose} disabled={composing}>
            {composing ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                {t('strategyLibrary.brief.composing')}
              </>
            ) : (
              <>
                <Sparkles className="mr-2 h-4 w-4" />
                {t('strategyLibrary.brief.composeCta')}
              </>
            )}
          </Button>
        </CardContent>
      </Card>
    )
  }

  const composedAtLabel = brief.composed_at
    ? formatDateTime(brief.composed_at)
    : ''

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm text-muted-foreground">
          {composedAtLabel
            ? t('strategyLibrary.brief.composedAt', { when: composedAtLabel })
            : null}
        </div>
        <div className="flex gap-2">
          {brief.has_pdf && (
            <Button asChild variant="outline" size="sm">
              <a href={pdfHref} download>
                {t('strategyLibrary.brief.downloadPdf')}
              </a>
            </Button>
          )}
          <Button onClick={compose} disabled={composing} size="sm">
            {composing ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                {t('strategyLibrary.brief.recomposing')}
              </>
            ) : (
              <>
                <Sparkles className="mr-2 h-4 w-4" />
                {t('strategyLibrary.brief.recompose')}
              </>
            )}
          </Button>
        </div>
      </div>

      {brief.is_stale && (
        <Alert>
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{t('strategyLibrary.brief.staleBanner')}</AlertDescription>
        </Alert>
      )}

      <Card>
        <CardContent className="pt-6">
          <MarkdownView value={brief.content_md} />
        </CardContent>
      </Card>
    </div>
  )
}
