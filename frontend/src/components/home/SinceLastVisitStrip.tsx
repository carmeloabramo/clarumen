import { useTranslation } from 'react-i18next'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'

type SinceLastVisit = {
  last_visit_at: string | null
  new_achievements: number
  new_jobs: number
  new_coach_activity: number
  completed_personality_tests: string[]
}

export default function SinceLastVisitStrip({ data }: { data: SinceLastVisit }) {
  const { t } = useTranslation()
  const empty =
    data.new_achievements === 0 &&
    data.new_jobs === 0 &&
    data.new_coach_activity === 0 &&
    data.completed_personality_tests.length === 0
  return (
    <Card>
      <CardContent className="p-5">
        <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-3">
          {t('home.sinceLastVisit.title')}
        </h3>
        {data.last_visit_at === null ? (
          <p className="text-sm text-muted-foreground">{t('home.sinceLastVisit.firstVisit')}</p>
        ) : empty ? (
          <p className="text-sm text-muted-foreground">{t('home.sinceLastVisit.empty')}</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {data.new_achievements > 0 && (
              <Badge variant="secondary">+{data.new_achievements} {t('home.sinceLastVisit.achievements')}</Badge>
            )}
            {data.new_jobs > 0 && (
              <Badge variant="secondary">+{data.new_jobs} {t('home.sinceLastVisit.jobs')}</Badge>
            )}
            {data.new_coach_activity > 0 && (
              <Badge variant="secondary">+{data.new_coach_activity} {t('home.sinceLastVisit.coach')}</Badge>
            )}
            {data.completed_personality_tests.length > 0 && (
              <Badge variant="secondary">
                +{data.completed_personality_tests.length} {t('home.sinceLastVisit.personality')}
              </Badge>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
