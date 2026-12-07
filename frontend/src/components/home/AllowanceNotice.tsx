import { Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { formatDate } from '@/lib/formatDate'

export type AiAllowance = { reached: boolean; renews_at: string }

/**
 * Paid/comp 30-day AI allowance notice (0283). The backend sends it only
 * from 80% used, so there is no meter to show: one calm line with the
 * renewal date, or nothing.
 */
export default function AllowanceNotice({ allowance }: { allowance: AiAllowance | null | undefined }) {
  const { t } = useTranslation()
  if (!allowance) return null
  const date = formatDate(allowance.renews_at, { day: 'numeric', month: 'long' })
  return (
    <Alert className="bg-muted/40 border-hairline text-foreground">
      <Info className="h-4 w-4" />
      <AlertDescription>
        {allowance.reached ? t('budget.allowance', { date }) : t('budget.runningLow', { date })}
      </AlertDescription>
    </Alert>
  )
}
