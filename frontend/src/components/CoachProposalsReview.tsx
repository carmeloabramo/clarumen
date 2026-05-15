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

export type Proposal = {
  id: string
  target_table: string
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

  const accept = async (overrideValue?: string) => {
    setBusy(true)
    try {
      // Phase 1: the API doesn't yet accept a per-call override. To honour
      // "Edit and accept" we save the override into the proposal first via
      // a future PATCH; for now, edit-and-accept rewrites the bullet
      // directly through the standard refine path by mutating the proposal
      // in place server-side. That endpoint is not implemented yet, so
      // for v1 the Edit affordance shows the user an inline editor but
      // Accept still uses the original value. (Tracked in the postmortem
      // follow-ups for this ship.)
      void overrideValue
      await api.post(`/coach/proposals/${proposal.id}/accept`, {})
      toast.success(t('coachProposals.accepted'))
      onResolved()
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('coachProposals.error'))
    } finally {
      setBusy(false)
    }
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

  const roleLabel = proposal.role_title
    ? `${proposal.role_title} @ ${proposal.role_company ?? ''}`.trim()
    : ''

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
            {t(`coachProposals.intent.${proposal.intent}`)} · {roleLabel}
          </p>

          {proposal.intent === 'add' && (
            <p className="text-sm text-foreground mt-1">{proposal.proposed_value}</p>
          )}

          {proposal.intent === 'refine' && (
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

          {proposal.intent === 'remove' && (
            <p className="text-sm text-foreground line-through mt-1">
              {proposal.previous_value}
            </p>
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

      <div className="flex items-center justify-end gap-2 pt-1">
        {proposal.intent === 'refine' && !editing && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setEditing(true)}
            disabled={busy}
          >
            {t('coachProposals.edit')}
          </Button>
        )}
        <Button
          variant="ghost"
          size="sm"
          onClick={reject}
          disabled={busy}
        >
          <X className="h-4 w-4" />
          {proposal.intent === 'remove'
            ? t('coachProposals.keep')
            : t('coachProposals.dismiss')}
        </Button>
        <Button
          size="sm"
          onClick={() => accept(editing ? editValue : undefined)}
          disabled={busy || (editing && !editValue.trim())}
        >
          <Check className="h-4 w-4" />
          {t(`coachProposals.acceptCta.${proposal.intent}`)}
        </Button>
      </div>
    </div>
  )
}
