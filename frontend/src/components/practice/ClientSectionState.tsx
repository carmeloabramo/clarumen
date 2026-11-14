import { Lock } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { EmptyState } from '@/components/app/EmptyState'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'

/** The scope isn't shared (or stopped being). Deliberately not an empty state
 * and not an error: the coach must not read "nothing there" into a choice. */
export function NotSharedPanel({ name }: { name: string }) {
  const { t } = useTranslation()
  return (
    <EmptyState
      icon={<Lock className="h-5 w-5" aria-hidden />}
      title={t('practice.client.notShared.title')}
      description={t('practice.client.notShared.body', { name })}
    />
  )
}

export function SectionError({ onRetry }: { onRetry: () => void }) {
  const { t } = useTranslation()
  return (
    <div className="space-y-3 py-4">
      <p className="text-sm text-destructive" role="alert">{t('practice.client.sectionFailed')}</p>
      <Button variant="outline" size="sm" onClick={onRetry}>{t('common.tryAgain')}</Button>
    </div>
  )
}

export function SectionSkeleton() {
  return (
    <div className="space-y-3 py-4" aria-hidden>
      <Skeleton className="h-6 w-1/3" />
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-24 w-full" />
    </div>
  )
}

export function MutedLine({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>
}
