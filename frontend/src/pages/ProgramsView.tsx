import { useTranslation } from 'react-i18next'
import JourneyStrip from '../components/home/JourneyStrip'
import { buildPrograms, ProgramCards, ProgramCardsSkeleton, useProgramsData } from '../components/ProgramCards'
import { useSurfaceView } from '../hooks/useSurfaceView'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'

/**
 * Standing index of the four situational coaching programs (P2 — the
 * assessment's highest-priority IA fix). The programs were previously
 * invisible until their contextual trigger fired: the offer banner, the
 * promotion nudge, the Negotiate button, the fit report's "Discuss with
 * coach". Help indexed them but every link landed on a locked guard.
 *
 * Since 2026-09-06 (plan Step 0a) the cards themselves live in
 * `components/ProgramCards.tsx` and also render on the Coach page, which
 * is where this page is reached from now that Programs left the rail.
 * This page stays as the full index (with the journey strip and a retry
 * state) and every deep link to /programs keeps working.
 */
export default function ProgramsView() {
  const { t } = useTranslation()
  useSurfaceView('programs')
  const { jobs, roles, loadFailed, refetch } = useProgramsData()

  if (jobs === null || roles === null) {
    if (loadFailed) {
      return (
        <PageContainer size="md" className="space-y-4">
          <p className="text-sm text-destructive" role="alert">{t('common.error')}</p>
          <Button variant="outline" size="sm" onClick={refetch}>
            {t('common.tryAgain')}
          </Button>
        </PageContainer>
      )
    }
    return (
      <PageContainer size="md" className="space-y-6">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-10 w-full" />
        <ProgramCardsSkeleton />
      </PageContainer>
    )
  }

  return (
    <PageContainer size="md" className="space-y-8">
      <PageHeader
        title={t('programs.title')}
        description={t('programs.subtitle')}
        divider={false}
      />

      <JourneyStrip />

      <ProgramCards programs={buildPrograms(jobs, roles)} />
    </PageContainer>
  )
}
