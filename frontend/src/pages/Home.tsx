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
import WelcomeBanner from '../components/home/WelcomeBanner'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { motion, useReducedMotion, type Variants } from 'framer-motion'

const STAGGER_EASE = [0.16, 1, 0.3, 1] as const
const STAGGER_CONTAINER: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06 } },
}
const STAGGER_ITEM: Variants = {
  hidden: { opacity: 0, y: 10 },
  show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: STAGGER_EASE } },
}

type MoodEntry = { date: string; score: number }
type MoodToday = { score: number; note: string | null; logged_at: string }

type HomeSummary = {
  career_base_filled: boolean
  strategy_counts: { cvs: number; achievements: number; positioning: number }
  open_coach_session_id: string | null
  jobs_by_tier: { a: number; b: number; c: number }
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

// Mood check-in skip token — localStorage, keyed on today's UTC date so it
// auto-expires at midnight without a backend table. Psychology audit P0
// #19: the check-in previously blocked the home view when null, with no
// "not today" affordance; this restores autonomy.
const MOOD_SKIP_KEY = 'clarumen_mood_skipped_at'

function todayUtcKey(): string {
  return new Date().toISOString().slice(0, 10)
}

function moodIsSkippedToday(): boolean {
  if (typeof window === 'undefined') return false
  return window.localStorage.getItem(MOOD_SKIP_KEY) === todayUtcKey()
}

function markMoodSkippedToday(): void {
  if (typeof window === 'undefined') return
  window.localStorage.setItem(MOOD_SKIP_KEY, todayUtcKey())
}

// Mood utility (P0 #21): compute "this week vs last week" from the 14-day
// history so the user gets value back from the data they're logging,
// rather than letting MoodSparkline be pure decoration. Returns null when
// either half has zero entries (can't average), so the caller renders
// nothing rather than a misleading "no change" message.
type MoodTrend = { current: number; prior: number; delta: number; direction: 'up' | 'down' | 'flat' }
function computeMoodTrend(history: Array<{ date: string; score: number }>): MoodTrend | null {
  if (history.length < 4) return null
  const sorted = [...history].sort((a, b) => (a.date < b.date ? -1 : 1))
  const cutoff = sorted.length - 7
  const prior = sorted.slice(0, cutoff)
  const current = sorted.slice(cutoff)
  if (prior.length === 0 || current.length === 0) return null
  const avg = (xs: Array<{ score: number }>) => xs.reduce((a, b) => a + b.score, 0) / xs.length
  const c = avg(current)
  const p = avg(prior)
  const d = c - p
  return {
    current: c,
    prior: p,
    delta: d,
    direction: Math.abs(d) < 0.25 ? 'flat' : d > 0 ? 'up' : 'down',
  }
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
  // ALL hooks in this component must be declared above the
  // skeleton-loading early-return below (Rules of Hooks). Render 1
  // returns the skeleton; render 2 continues past it after the
  // fetches resolve. Any hook placed below the early-return runs on
  // render 2 but not render 1, causing React error #310. The lint
  // rule react-hooks/rules-of-hooks (enabled via eslint.config.js)
  // catches this at editor save-time — don't disable it.
  const [moodSkipped, setMoodSkipped] = useState<boolean>(() => moodIsSkippedToday())
  const reduce = useReducedMotion()

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setAccount).catch(() => null)
    api.get<HomeSummary>('/accounts/me/home-summary').then(setSummary).catch(() => null)
  }, [])

  if (!account || !summary) {
    return (
      <PageContainer size="md" className="space-y-8">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map(i => <Skeleton key={i} className="h-20" />)}
        </div>
      </PageContainer>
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
  const onMoodSkip = () => {
    markMoodSkippedToday()
    setMoodSkipped(true)
  }
  const onReflectionSaved = (content: string) => {
    setSummary({ ...summary, weekly_reflection: { ...summary.weekly_reflection, current_content: content } })
  }

  const tiles = buildFocusTiles(account, summary, t)
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  // P0 #28 — first-visit home widget gate. Until the account has any
  // meaningful product data, render only the focus card (and mood prompt
  // above it). Widgets below it (Wins / Since-last-visit / Weekly
  // reflection / stats grid) are empty noise on day 1 and bury the one
  // action the user should take next.
  const hasAnyData =
    summary.career_base_filled ||
    jobsTotal > 0 ||
    summary.strategy_counts.cvs > 0 ||
    summary.strategy_counts.achievements > 0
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

  const moodTrend = computeMoodTrend(summary.mood.history_14d)
  const moodTrendKey: 'home.mood.weeklyTrendFlat' | 'home.mood.weeklyTrendUp' | 'home.mood.weeklyTrendDown' | null = moodTrend
    ? moodTrend.direction === 'flat'
      ? 'home.mood.weeklyTrendFlat'
      : moodTrend.direction === 'up'
      ? 'home.mood.weeklyTrendUp'
      : 'home.mood.weeklyTrendDown'
    : null

  return (
    <PageContainer size="md" className="space-y-6">
      <WelcomeBanner />
      <PageHeader
        title={t('home.greetingWith', { greeting: t(greetingKey()), name: account.name })}
        divider={false}
        actions={
          <div className="flex items-center gap-3">
            {summary.mood.history_14d.length >= 2 && (
              <div className="flex flex-col items-end gap-0.5">
                <MoodSparkline points={summary.mood.history_14d} />
                {moodTrendKey && (
                  <p
                    className="text-[10px] text-muted-foreground/70 tabular-nums"
                    aria-live="polite"
                  >
                    {t(moodTrendKey)}
                  </p>
                )}
              </div>
            )}
            {account.intent_path && (
              <Badge variant="secondary" className="capitalize">
                {account.intent_path}
              </Badge>
            )}
          </div>
        }
      />

      {summary.mood.today === null && !moodSkipped && (
        <MoodCheckIn onLogged={onMoodLogged} onSkip={onMoodSkip} />
      )}

      <TodayFocusCard tiles={tiles} />

      {hasAnyData && (
        <motion.div
          className="grid gap-4 md:grid-cols-2"
          initial={reduce ? false : 'hidden'}
          whileInView={reduce ? undefined : 'show'}
          viewport={{ once: true, margin: '-80px' }}
          variants={reduce ? undefined : STAGGER_CONTAINER}
        >
          <motion.div variants={reduce ? undefined : STAGGER_ITEM}><WinsPanel wins={summary.wins_this_week} /></motion.div>
          <motion.div variants={reduce ? undefined : STAGGER_ITEM}><SinceLastVisitStrip data={summary.since_last_visit} /></motion.div>
        </motion.div>
      )}

      {hasAnyData && showReflection && (
        <WeeklyReflection
          initialContent={summary.weekly_reflection.current_content}
          lastWeekContent={summary.weekly_reflection.last_week_content}
          onSaved={onReflectionSaved}
        />
      )}

      {hasAnyData && (
        <motion.div
          className="grid grid-cols-2 md:grid-cols-4 gap-4"
          initial={reduce ? false : 'hidden'}
          whileInView={reduce ? undefined : 'show'}
          viewport={{ once: true, margin: '-80px' }}
          variants={reduce ? undefined : STAGGER_CONTAINER}
        >
          {stats.map(stat => (
            <motion.div key={stat.label} variants={reduce ? undefined : STAGGER_ITEM}>
              <Link to={stat.href} className="block h-full">
                <Card className="border-hairline shadow-xs hover:border-border-strong transition-colors h-full">
                  <CardContent className="p-4">
                    <p className="text-[11px] uppercase tracking-[0.1em] text-muted-foreground mb-1.5">{stat.label}</p>
                    <p className="text-base font-medium tracking-tight text-foreground">{stat.value}</p>
                  </CardContent>
                </Card>
              </Link>
            </motion.div>
          ))}
        </motion.div>
      )}
    </PageContainer>
  )
}
