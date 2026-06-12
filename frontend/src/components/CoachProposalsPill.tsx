import { Sparkle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'

type Props = {
  count: number
  onReview: () => void
  className?: string
}

// Pending coach-extracted proposals pill. Rendered on BOTH Career Base and
// Strategy Library (proposals surface wherever the user happens to be) —
// extracted here after the two pages carried byte-identical copies.
export default function CoachProposalsPill({ count, onReview, className }: Props) {
  const { t } = useTranslation()
  return (
    <button
      type="button"
      onClick={onReview}
      className={cn(
        'w-full text-left text-sm rounded-md border border-primary/30 bg-primary/5 px-3 py-2 hover:bg-primary/10 transition-colors flex items-center gap-2',
        className,
      )}
    >
      <Sparkle className="h-4 w-4 text-primary" />
      <span className="flex-1">{t('coachProposals.pendingPill', { count })}</span>
      <span className="text-xs text-primary underline">{t('coachProposals.review')}</span>
    </button>
  )
}
