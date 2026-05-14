import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Account } from '../types'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import MoodCheckIn from '../components/home/MoodCheckIn'
import MoodSparkline from '../components/home/MoodSparkline'
import WinsPanel from '../components/home/WinsPanel'
import SinceLastVisitStrip from '../components/home/SinceLastVisitStrip'
import WeeklyReflection from '../components/home/WeeklyReflection'
import TodayFocusCard, { FocusTile } from '../components/home/TodayFocusCard'

type MoodEntry = { date: string; score: number }
type MoodToday = { score: number; note: string | null; logged_at: string }

type HomeSummary = {
  career_base_filled: boolean
  strategy_counts: { cvs: number; achievements: number; positioning: number }
  open_coach_session_id: string | null
  jobs_by_tier: { a: number; b: number; c: number }
  recent_activity: Array<{ kind: string; label: string; ts: string; href: string }>
  mood: { today: MoodToday | null; history_14d: MoodEntry[] }
  since_last_visit: {
    last_visit_at: string | null
    new_achievements: number
    new_jobs: number
    new_coach_activity: number
    completed_personality_tests: string[]
  }
  wins_this_week: Array<{ kind: string; label: string; ts: string; href: string | null }>
  weekly_reflection: {
    current_week_start: string
    current_content: string | null
    last_week_content: string | null
  }
}

function greetingKey(): 'home.greetingMorning' | 'home.greetingAfternoon' | 'home.greetingEvening' {
  const h = new Date().getHours()
  if (h < 12) return 'home.greetingMorning'
  if (h < 17) return 'home.greetingAfternoon'
  return 'home.greetingEvening'
}

function buildFocusTiles(account: Account, summary: HomeSummary, t: TFunction): FocusTile[] {
  const tiles: FocusTile[] = []
  if (!summary.career_base_filled) {
    tiles.push({
      label: t('home.actions.buildCareerBase'),
      sub: t('home.actions.buildCareerBaseSub'),
      href: '/career-base',
    })
  }
  if (summary.open_coach_session_id) {
    tiles.push({
      label: t('home.actions.resumeCoach'),
      sub: t('home.actions.resumeCoachSub'),
      href: '/coach',
    })
  } else if (account.intent_path === 'searcher' || summary.career_base_filled) {
    tiles.push({
      label: t('home.actions.startCoach'),
      sub: t('home.actions.startCoachSub'),
      href: '/coach',
    })
  }
  if (summary.career_base_filled) {
    tiles.push({
      label: t('home.actions.logAchievement'),
      sub: t('home.actions.logAchievementSub'),
      href: '/strategy',
    })
  }
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  tiles.push(
    jobsTotal === 0
      ? {
          label: t('home.actions.addFirstJob'),
          sub: t('home.actions.addFirstJobSub'),
          href: '/board',
        }
      : {
          label: t('home.actions.reviewPipeline'),
          sub: t('home.actions.reviewPipelineSub', { count: jobsTotal }),
          href: '/board',
        }
  )
  return tiles.slice(0, 3)
}

function isWeekendUtc(d: Date): boolean {
  const day = d.getUTCDay()
  return day === 6 || day === 0
}

export default function Home() {
  const { t } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)
  const [summary, setSummary] = useState<HomeSummary | null>(null)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setAccount).catch(() => null)
    api.get<HomeSummary>('/accounts/me/home-summary').then(setSummary).catch(() => null)
  }, [])

  if (!account || !summary) {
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

  const onMoodLogged = (m: MoodToday) => {
    setSummary({
      ...summary,
      mood: {
        today: m,
        history_14d: [
          ...summary.mood.history_14d.filter((p) => p.date !== m.logged_at.slice(0, 10)),
          { date: m.logged_at.slice(0, 10), score: m.score },
        ],
      },
    })
  }
  const onReflectionSaved = (content: string) => {
    setSummary({ ...summary, weekly_reflection: { ...summary.weekly_reflection, current_content: content } })
  }

  const tiles = buildFocusTiles(account, summary, t)
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  const stats = [
    {
      label: t('home.stats.careerFoundation'),
      value: summary.career_base_filled ? t('home.stats.careerBaseReady') : t('home.stats.careerBaseEmpty'),
      href: '/career-base',
    },
    { label: t('home.stats.positioningVariants'), value: summary.strategy_counts.cvs, href: '/strategy' },
    { label: t('home.stats.pipeline'), value: jobsTotal, href: '/board' },
    { label: t('home.stats.topFitRoles'), value: summary.jobs_by_tier.a, href: '/board' },
  ]

  const showReflection =
    summary.weekly_reflection.current_content === null && isWeekendUtc(new Date())

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <p className="text-2xl font-semibold text-foreground">
          {t('home.greetingWith', { greeting: t(greetingKey()), name: account.name })}
        </p>
        <div className="flex items-center gap-3">
          {summary.mood.history_14d.length >= 2 && (
            <MoodSparkline points={summary.mood.history_14d} />
          )}
          {account.intent_path && (
            <Badge variant="secondary" className="capitalize">
              {account.intent_path}
            </Badge>
          )}
        </div>
      </div>

      {summary.mood.today === null && <MoodCheckIn onLogged={onMoodLogged} />}

      <TodayFocusCard tiles={tiles} />

      <div className="grid gap-4 md:grid-cols-2">
        <WinsPanel wins={summary.wins_this_week} />
        <SinceLastVisitStrip data={summary.since_last_visit} />
      </div>

      {showReflection && (
        <WeeklyReflection
          initialContent={summary.weekly_reflection.current_content}
          lastWeekContent={summary.weekly_reflection.last_week_content}
          onSaved={onReflectionSaved}
        />
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {stats.map(stat => (
          <Link key={stat.label} to={stat.href} className="block">
            <Card className="hover:border-primary transition-colors h-full">
              <CardContent className="p-4">
                <p className="text-xs text-muted-foreground mb-1">{stat.label}</p>
                <p className="font-semibold text-foreground">{stat.value}</p>
              </CardContent>
            </Card>
          </Link>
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
