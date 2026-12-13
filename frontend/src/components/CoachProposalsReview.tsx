import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowRight, Check, MessageSquare, Plus, Trash2, X } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import CoachCaptureBody, {
  CAPTURE_ACCEPT_KEYS,
  CAPTURE_LABEL_KEYS,
  captureKind,
} from '@/components/CoachCaptureBody'

export type Proposal = {
  id: string
  target_table:
    | 'career_roles'
    | 'achievements'
    | 'positioning_docs'
    | 'master_cvs'
    | 'jobs'
    | 'credentials'
    | 'external_test_results'
    | 'user_notes'
    | string
  target_id: string
  field: string
  intent: 'add' | 'refine' | 'remove'
  target_index: number | null
  proposed_value: string | null
  previous_value: string | null
  source_message_index: number | null
  rationale: string | null
  status: string
  soft_suggestion: boolean
  coach_session_id: string
  role_title: string | null
  role_company: string | null
  achievement_title: string | null
  positioning_excerpt: string | null
}

type AchievementPayload = {
  title: string
  context?: string | null
  metric?: string | null
  skills?: string[]
  role_id?: string | null
}

function tryParseAchievement(raw: string | null): AchievementPayload | null {
  if (!raw) return null
  try {
    const data = JSON.parse(raw)
    if (data && typeof data === 'object' && typeof data.title === 'string') {
      return data as AchievementPayload
    }
  } catch {
    // Not JSON — fall through.
  }
  return null
}

type MasterCVPayload = {
  variant: string
  role_ids: string[]
  achievement_ids_by_role: Record<string, string[]>
  rationale?: string | null
  title?: string
  target_audience?: string | null
}

function tryParseMasterCV(raw: string | null): MasterCVPayload | null {
  if (!raw) return null
  try {
    const data = JSON.parse(raw)
    if (
      data &&
      typeof data === 'object' &&
      typeof data.variant === 'string' &&
      Array.isArray(data.role_ids) &&
      // achievement_ids_by_role is optional on previous_value (empty
      // slots) but when present must be an object — not an array, not
      // a primitive. Tighter than the original variant+role_ids gate
      // so the MasterCVPayload cast stays honest as the type grows.
      (data.achievement_ids_by_role === undefined ||
        (typeof data.achievement_ids_by_role === 'object' &&
          data.achievement_ids_by_role !== null &&
          !Array.isArray(data.achievement_ids_by_role)))
    ) {
      return data as MasterCVPayload
    }
  } catch {
    // Not JSON — fall through.
  }
  return null
}

function countAchievements(map: Record<string, string[]> | undefined): number {
  if (!map) return 0
  let n = 0
  for (const list of Object.values(map)) n += list.length
  return n
}

// Static lookup tables: keep template-literal i18n keys out of the call
// sites so the i18next.d.ts augmentation can validate every leaf at
// build time. Pattern established by the help-page postmortem
// (Record<Enum, TranslationKey>) — the as-const here propagates the
// literal types through TS strict-mode key checking.
const INTENT_LABEL_KEYS = {
  career_roles: {
    add: 'coachProposals.intent.add',
    refine: 'coachProposals.intent.refine',
    remove: 'coachProposals.intent.remove',
  },
  achievements: {
    add: 'coachProposals.intent.achievementsAdd',
    refine: 'coachProposals.intent.achievementsRefine',
    remove: 'coachProposals.intent.achievementsRemove',
  },
  positioning_docs: {
    add: 'coachProposals.intent.positioningAdd',
    refine: 'coachProposals.intent.positioningRefine',
    remove: 'coachProposals.intent.positioningRemove',
  },
  master_cvs: {
    // master_cvs is refine-only — `add` and `remove` are never emitted
    // by the extractor, but the type system needs the three keys.
    add: 'coachProposals.intent.masterCvRefine',
    refine: 'coachProposals.intent.masterCvRefine',
    remove: 'coachProposals.intent.masterCvRefine',
  },
} as const

const ACCEPT_CTA_KEYS = {
  career_roles: {
    add: 'coachProposals.acceptCta.add',
    refine: 'coachProposals.acceptCta.refine',
    remove: 'coachProposals.acceptCta.remove',
  },
  achievements: {
    add: 'coachProposals.acceptCta.achievementsAdd',
    refine: 'coachProposals.acceptCta.achievementsRefine',
    remove: 'coachProposals.acceptCta.achievementsRemove',
  },
  positioning_docs: {
    add: 'coachProposals.acceptCta.positioningAdd',
    refine: 'coachProposals.acceptCta.positioningRefine',
    remove: 'coachProposals.acceptCta.positioningRemove',
  },
  master_cvs: {
    add: 'coachProposals.acceptCta.masterCv',
    refine: 'coachProposals.acceptCta.masterCv',
    remove: 'coachProposals.acceptCta.masterCv',
  },
} as const

type KnownTarget = keyof typeof INTENT_LABEL_KEYS

function knownTarget(t: string): KnownTarget {
  // Defaults to career_roles when the backend ever introduces a new
  // target_table the frontend hasn't been deployed to handle yet —
  // keeps the card rendering with sensible (if generic) labels.
  if (t === 'achievements' || t === 'positioning_docs' || t === 'master_cvs') return t
  return 'career_roles'
}

type Props = {
  open: boolean
  onOpenChange: (open: boolean) => void
  proposals: Proposal[] | null
  loading: boolean
  /** Called after a proposal is resolved (accepted/rejected) so the host
   * can refresh the role list and the pending count. */
  onResolved: () => void
}

function intentIcon(intent: Proposal['intent']) {
  if (intent === 'add') return <Plus className="h-4 w-4 text-primary" />
  if (intent === 'remove') return <Trash2 className="h-4 w-4 text-destructive" />
  return <ArrowRight className="h-4 w-4 text-amber-600" />
}

export default function CoachProposalsReview({
  open,
  onOpenChange,
  proposals,
  loading,
  onResolved,
}: Props) {
  const { t } = useTranslation()

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="flex flex-col p-0 w-full sm:max-w-lg sm:w-[32rem]">
        <SheetHeader className="px-4 py-3 border-b border-border">
          <SheetTitle>{t('coachProposals.title')}</SheetTitle>
          <SheetDescription className="text-xs">
            {t('coachProposals.subtitle')}
          </SheetDescription>
        </SheetHeader>
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {loading && (
            <>
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-24 w-full" />
            </>
          )}
          {!loading && proposals !== null && proposals.length === 0 && (
            <p className="text-sm text-muted-foreground text-center py-8">
              {t('coachProposals.empty')}
            </p>
          )}
          {!loading &&
            proposals?.map(p => (
              <ProposalCard key={p.id} proposal={p} onResolved={onResolved} />
            ))}
        </div>
      </SheetContent>
    </Sheet>
  )
}

function ProposalCard({
  proposal,
  onResolved,
}: {
  proposal: Proposal
  onResolved: () => void
}) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  const [editValue, setEditValue] = useState(proposal.proposed_value ?? '')

  const accept = async () => {
    setBusy(true)
    try {
      await api.post(`/coach/proposals/${proposal.id}/accept`, {})
      toast.success(t(capture ? 'coachProposals.capture.saved' : 'coachProposals.accepted'))
      onResolved()
    } catch (e) {
      // A tidy card whose target changed elsewhere is retired server-side
      // (409 tidy_stale); refresh so it leaves the sheet.
      const stale =
        e instanceof ApiError &&
        (e.detail as { code?: string } | undefined)?.code === 'tidy_stale'
      toast.error(
        stale
          ? t('coachProposals.capture.tidy.stale')
          : e instanceof ApiError
            ? e.message
            : t('coachProposals.error'),
      )
      if (stale) onResolved()
    } finally {
      setBusy(false)
    }
  }

  const cancelEdit = () => {
    setEditing(false)
    setEditValue(proposal.proposed_value ?? '')
  }

  const reject = async () => {
    setBusy(true)
    try {
      await api.post(`/coach/proposals/${proposal.id}/reject`, {})
      onResolved()
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('coachProposals.error'))
    } finally {
      setBusy(false)
    }
  }

  const isRole = proposal.target_table === 'career_roles'
  const isAchievement = proposal.target_table === 'achievements'
  const isPositioning = proposal.target_table === 'positioning_docs'
  const isMasterCV = proposal.target_table === 'master_cvs'

  const masterCvProposed = isMasterCV ? tryParseMasterCV(proposal.proposed_value) : null
  const masterCvPrevious = isMasterCV ? tryParseMasterCV(proposal.previous_value) : null

  const subtitleLabel = isRole
    ? proposal.role_title
      ? `${proposal.role_title} @ ${proposal.role_company ?? ''}`.trim()
      : ''
    : isAchievement
    ? t('coachProposals.targetLabel.achievement')
    : isMasterCV
    ? // Show the slot variant + (when known) the user's slot title, so
      // the card header makes the target obvious before the body diff.
      (masterCvPrevious?.title?.trim()
        ? `${masterCvProposed?.variant ?? ''} · ${masterCvPrevious.title}`
        : (masterCvProposed?.variant ?? ''))
    : t('coachProposals.targetLabel.positioning')

  // Per-surface intent label: roles use the original `intent.{add|refine|remove}`
  // keys; achievements + positioning have their own ("Add to library", etc.).
  const target = knownTarget(proposal.target_table)
  const capture = captureKind(proposal)
  const intentLabelKey = capture
    ? CAPTURE_LABEL_KEYS[capture]
    : INTENT_LABEL_KEYS[target][proposal.intent]
  const acceptKey = capture ? CAPTURE_ACCEPT_KEYS[capture] : ACCEPT_CTA_KEYS[target][proposal.intent]

  // The inline Edit-and-accept affordance is wired only for role bullets
  // today — achievement and positioning refines have richer payloads that
  // do not map to a single text input. The card hides Edit for those two
  // surfaces; users can dismiss + go to /strategy if they want to tweak.
  const editable = isRole && proposal.intent === 'refine'

  const achievementProposed = isAchievement ? tryParseAchievement(proposal.proposed_value) : null
  const achievementPrevious = isAchievement ? tryParseAchievement(proposal.previous_value) : null

  return (
    <div
      className={cn(
        'border border-border rounded-lg p-3 space-y-2 bg-card',
        proposal.soft_suggestion && 'border-dashed bg-muted/30',
      )}
    >
      <div className="flex items-start gap-2">
        <div className="mt-0.5">{intentIcon(proposal.intent)}</div>
        <div className="flex-1 min-w-0">
          <p className="text-xs text-muted-foreground">
            {t(intentLabelKey)}
            {!capture && subtitleLabel ? ` · ${subtitleLabel}` : ''}
          </p>

          {capture && <CoachCaptureBody kind={capture} proposedValue={proposal.proposed_value} />}

          {/* Body — per-surface variants */}
          {!capture && isRole && proposal.intent === 'add' && (
            <p className="text-sm text-foreground mt-1">{proposal.proposed_value}</p>
          )}
          {!capture && isRole && proposal.intent === 'refine' && (
            <div className="mt-1 space-y-1">
              <p className="text-xs text-muted-foreground">
                {t('coachProposals.currentlyHave')}
              </p>
              <p className="text-sm text-muted-foreground line-through">
                {proposal.previous_value}
              </p>
              <p className="text-xs text-muted-foreground mt-2">
                {t('coachProposals.suggestedChange')}
              </p>
              {editing ? (
                <Input
                  value={editValue}
                  onChange={e => setEditValue(e.target.value)}
                  maxLength={120}
                  autoFocus
                />
              ) : (
                <p className="text-sm text-foreground">{proposal.proposed_value}</p>
              )}
            </div>
          )}
          {!capture && isRole && proposal.intent === 'remove' && (
            <p className="text-sm text-foreground line-through mt-1">
              {proposal.previous_value}
            </p>
          )}

          {isAchievement && proposal.intent === 'add' && achievementProposed && (
            <div className="mt-1">
              <p className="text-sm text-foreground font-medium">{achievementProposed.title}</p>
              {achievementProposed.metric && (
                <p className="text-xs text-muted-foreground italic">{achievementProposed.metric}</p>
              )}
            </div>
          )}
          {isAchievement && proposal.intent === 'refine' && (
            <div className="mt-1 space-y-1">
              <p className="text-xs text-muted-foreground">
                {t('coachProposals.currentlyHave')}
              </p>
              <p className="text-sm text-muted-foreground line-through">
                {achievementPrevious?.title ?? proposal.achievement_title ?? ''}
              </p>
              <p className="text-xs text-muted-foreground mt-2">
                {t('coachProposals.suggestedChange')}
              </p>
              <p className="text-sm text-foreground">
                {achievementProposed?.title ?? ''}
              </p>
              {achievementProposed?.metric && (
                <p className="text-xs text-muted-foreground italic">{achievementProposed.metric}</p>
              )}
            </div>
          )}
          {isAchievement && proposal.intent === 'remove' && (
            <p className="text-sm text-foreground line-through mt-1">
              {achievementPrevious?.title ?? proposal.achievement_title ?? ''}
            </p>
          )}

          {isPositioning && proposal.intent === 'add' && (
            <p className="text-sm text-foreground mt-1 whitespace-pre-wrap">
              {proposal.proposed_value}
            </p>
          )}
          {isPositioning && proposal.intent === 'refine' && (
            <div className="mt-1 space-y-1">
              <p className="text-xs text-muted-foreground">
                {t('coachProposals.currentlyHave')}
              </p>
              <p className="text-sm text-muted-foreground line-through whitespace-pre-wrap">
                {proposal.previous_value}
              </p>
              <p className="text-xs text-muted-foreground mt-2">
                {t('coachProposals.suggestedChange')}
              </p>
              <p className="text-sm text-foreground whitespace-pre-wrap">
                {proposal.proposed_value}
              </p>
            </div>
          )}
          {isPositioning && proposal.intent === 'remove' && (
            <p className="text-sm text-foreground line-through mt-1 whitespace-pre-wrap">
              {proposal.previous_value}
            </p>
          )}

          {isMasterCV && masterCvProposed && (
            <div className="mt-1 space-y-1.5">
              <p className="text-sm text-foreground">
                {t('coachProposals.masterCv.summary', {
                  roles: masterCvProposed.role_ids.length,
                  achievements: countAchievements(masterCvProposed.achievement_ids_by_role),
                })}
              </p>
              {masterCvPrevious && (masterCvPrevious.role_ids.length > 0 || countAchievements(masterCvPrevious.achievement_ids_by_role) > 0) && (
                <p className="text-xs text-amber-700 dark:text-amber-500">
                  {t('coachProposals.masterCv.replaces', {
                    prevRoles: masterCvPrevious.role_ids.length,
                    prevAchievements: countAchievements(masterCvPrevious.achievement_ids_by_role),
                  })}
                </p>
              )}
              <p className="text-xs text-muted-foreground">
                {t('coachProposals.masterCv.composeReminderInline')}
              </p>
            </div>
          )}

          {proposal.rationale && (
            <p className="text-xs text-muted-foreground italic mt-2">
              {proposal.rationale}
            </p>
          )}

          {proposal.soft_suggestion && (
            <p className="text-xs text-muted-foreground mt-2 flex items-center gap-1">
              <MessageSquare className="h-3 w-3" />
              {t('coachProposals.softSuggestion')}
            </p>
          )}
        </div>
      </div>

      {editing && (
        <p className="text-xs text-muted-foreground italic pt-1">
          {t('coachProposals.editPending')}
        </p>
      )}
      <div className="flex items-center justify-end gap-2 pt-1">
        {editable && !editing && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setEditing(true)}
            disabled={busy}
          >
            {t('coachProposals.edit')}
          </Button>
        )}
        {editing && (
          <Button
            variant="ghost"
            size="sm"
            onClick={cancelEdit}
            disabled={busy}
          >
            {t('coachProposals.cancelEdit')}
          </Button>
        )}
        <Button
          variant="ghost"
          size="sm"
          onClick={reject}
          disabled={busy || editing}
        >
          <X className="h-4 w-4" />
          {proposal.intent === 'remove'
            ? t('coachProposals.keep')
            : t('coachProposals.dismiss')}
        </Button>
        <Button
          size="sm"
          onClick={accept}
          disabled={busy || editing}
        >
          <Check className="h-4 w-4" />
          {t(acceptKey)}
        </Button>
      </div>
    </div>
  )
}
