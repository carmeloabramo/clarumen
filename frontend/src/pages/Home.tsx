import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { api } from '../api'
import { Profile } from '../types'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

type HomeSummary = {
  career_base_filled: boolean
  strategy_counts: { cvs: number; achievements: number; positioning: number }
  open_coach_session_id: string | null
  jobs_by_tier: { a: number; b: number; c: number }
  recent_activity: Array<{ kind: string; label: string; ts: string; href: string }>
}

type NextAction = { label: string; sub: string; href: string }

function greetingKey(): 'home.greetingMorning' | 'home.greetingAfternoon' | 'home.greetingEvening' {
  const h = new Date().getHours()
  if (h < 12) return 'home.greetingMorning'
  if (h < 17) return 'home.greetingAfternoon'
  return 'home.greetingEvening'
}

function computeNextAction(profile: Profile, summary: HomeSummary, t: TFunction): NextAction {
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  if (!summary.career_base_filled) {
    return { label: t('home.actions.buildCareerBase'), sub: t('home.actions.buildCareerBaseSub'), href: '/career-base' }
  }
  if (summary.open_coach_session_id) {
    return { label: t('home.actions.resumeCoach'), sub: t('home.actions.resumeCoachSub'), href: '/coach' }
  }
  if (profile.intent_path === 'searcher') {
    return { label: t('home.actions.startCoach'), sub: t('home.actions.startCoachSub'), href: '/coach' }
  }
  if (jobsTotal === 0) {
    return { label: t('home.actions.addFirstJob'), sub: t('home.actions.addFirstJobSub'), href: '/board' }
  }
  return {
    label: t('home.actions.reviewPipeline'),
    sub: t('home.actions.reviewPipelineSub', { count: jobsTotal }),
    href: '/board',
  }
}

export default function Home() {
  const { t } = useTranslation()
  const [profile, setProfile] = useState<Profile | null>(null)
  const [summary, setSummary] = useState<HomeSummary | null>(null)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => null)
    api.get<HomeSummary>('/profiles/me/home-summary').then(setSummary).catch(() => null)
  }, [])

  if (!profile || !summary) {
    return (
      <div className="p-6 max-w-3xl mx-auto space-y-8">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map(i => <Skeleton key={i} className="h-20" />)}
        </div>
      </div>
    )
  }

  const action = computeNextAction(profile, summary, t)
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c

  const stats: Array<{ label: string; value: string | number }> = [
    { label: t('home.stats.careerBase'), value: summary.career_base_filled ? t('home.stats.careerBaseReady') : t('home.stats.careerBaseEmpty') },
    { label: t('home.stats.masterCvs'), value: summary.strategy_counts.cvs },
    { label: t('home.stats.jobsTracked'), value: jobsTotal },
    { label: t('home.stats.tierARoles'), value: summary.jobs_by_tier.a },
  ]

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-8">
      <div className="flex items-center justify-between">
        <p className="text-2xl font-semibold text-foreground">
          {t('home.greetingWith', { greeting: t(greetingKey()), name: profile.name })}
        </p>
        {profile.intent_path && (
          <Badge variant="secondary" className="capitalize">
            {profile.intent_path}
          </Badge>
        )}
      </div>

      <Link
        to={action.href}
        className="group block rounded-lg p-8 text-primary-foreground bg-primary hover:bg-primary/90 transition-colors"
      >
        <p className="text-xs uppercase tracking-wide mb-2 opacity-80">{t('home.nextStep')}</p>
        <div className="flex items-center justify-between">
          <div>
            <p className="text-xl font-semibold mb-1">{action.label}</p>
            <p className="text-sm opacity-80">{action.sub}</p>
          </div>
          <ArrowRight className="h-5 w-5 opacity-70 group-hover:translate-x-1 transition-transform" />
        </div>
      </Link>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {stats.map(stat => (
          <Card key={stat.label}>
            <CardContent className="p-4">
              <p className="text-xs text-muted-foreground mb-1">{stat.label}</p>
              <p className="font-semibold text-foreground">{stat.value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {summary.recent_activity.length > 0 && (
        <div>
          <h2 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-3">
            {t('home.recentActivity')}
          </h2>
          <Card>
            <CardContent className="p-0 divide-y divide-border">
              {summary.recent_activity.map((item, i) => (
                <Link
                  key={i}
                  to={item.href}
                  className="flex items-center justify-between px-4 py-3 group hover:bg-accent transition-colors"
                >
                  <span className="text-sm text-foreground group-hover:text-primary transition-colors">
                    {item.label}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {new Date(item.ts).toLocaleDateString()}
                  </span>
                </Link>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
