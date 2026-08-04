import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bookmark } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api } from '../api'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

type Props = {
  sessionId: string
  /** Zero-based index of the user message in `coach_sessions.messages`.
   * Maps to `source_message_index` on the resulting proposal so the
   * review UI can show provenance and the partial UNIQUE index from
   * migration 0064 (`uq_coach_extraction_user_saved_pending`) enforces
   * idempotency at the DB layer. */
  messageIdx: number
  /** When the host page renders its own proposals review UI (P1: /coach
   * does), the toast's Review action calls this instead of navigating
   * away mid-session to /career-base. */
  onSaved?: () => void
  className?: string
}

export default function SaveInsightButton({ sessionId, messageIdx, onSaved, className }: Props) {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)

  const save = async () => {
    if (busy) return
    setBusy(true)
    try {
      // Server is idempotent: a duplicate click returns the existing
      // pending proposal rather than 409-ing. Same toast either way —
      // the UX shouldn't distinguish "just saved" from "already saved"
      // and the partial UNIQUE index is the correctness backstop.
      //
      // The toast carries a Review action: the proposals review UI is
      // mounted on /career-base (and /strategy), not on this page — a
      // bare "review in proposals" toast named a destination the user
      // had no path to (P0 dead-end fix).
      await api.post(`/coach/sessions/${sessionId}/messages/${messageIdx}/save-insight`, {})
      toast.success(t('coachChat.bookmarkSavedToast'), {
        action: {
          label: t('coachProposals.review'),
          // Prefer the host's in-place review (P1: /coach mounts the
          // review sheet) — navigating away mid-session was the fallback.
          onClick: () => (onSaved ? onSaved() : nav('/career-base')),
        },
      })
    } catch {
      toast.error(t('coachChat.bookmarkErrorToast'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      onClick={save}
      disabled={busy}
      title={t('coachChat.bookmarkTooltip')}
      aria-label={t('coachChat.bookmarkTooltip')}
      className={cn('h-7 w-7 text-muted-foreground hover:text-primary', className)}
    >
      <Bookmark className="h-3.5 w-3.5" />
    </Button>
  )
}
