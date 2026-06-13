import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Account } from '../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { getLocalFlag, isFlagSet, setLocalFlag } from '@/lib/localFlags'
import MoodCheckIn from '../components/home/MoodCheckIn'
import MoodSparkline from '../components/home/MoodSparkline'
import ActivityFeed from '../components/home/ActivityFeed'
import WeeklyReflection from '../components/home/WeeklyReflection'
import TodayFocusCard, { FocusTile } from '../components/home/TodayFocusCard'
import WelcomeBanner from '../components/home/WelcomeBanner'
import OnboardingChecklist, { shouldShowChecklist } from '../components/home/OnboardingChecklist'
import { PageContainer } from '@/components/app/PageContainer'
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
  career_base_last_edited_at: string | null
  strategy_counts: { cvs: number; achievements: number; positioning: number }
  positioning_variant_names: string[]
  pipeline_breakdown: { interview: number; applied: number }
  top_fit_role_names: string[]
  open_coach_session_id: string | null
  coach_sessions_count: number
  career_model: {
    roles: number
    achievements: number
    assessments: number
    coach_sessions: number
  }
  jobs_by_tier: { a: number; b: number; c: number }
  mood: { today: MoodToday | null; history_14d: MoodEntry[] }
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

const MOOD_SKIP_KEY = 'clarumen_mood_skipped_at'
const COACH_NUDGE_DISMISS_KEY = 'clarumen_coach_nudge_dismissed'

function todayUtcKey(): string {
  return new Date().toISOString().slice(0, 10)
}

function moodIsSkippedToday(): boolean {
  return getLocalFlag(MOOD_SKIP_KEY) === todayUtcKey()
}

function markMoodSkippedToday(): void {
  setLocalFlag(MOOD_SKIP_KEY, todayUtcKey())
}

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
  // Pillar 1 (self-understanding) had zero inbound paths — once the base
  // is documented, an untouched assessments page earns a tile.
  if (summary.career_base_filled && summary.career_model.assessments === 0) {
    tiles.push({
      label: t('home.actions.takeAssessment'),
      sub: t('home.actions.takeAssessmentSub'),
      href: '/personality',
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

// Day-bucketed relative "edited N days ago" — avoids "ago" suffix
// proliferation in i18n; matches the bundle mock copy "Edited 4 days ago".
function daysAgo(iso: string | null): number | null {
  if (!iso) return null
  const t = new Date(iso).getTime()
  if (isNaN(t)) return null
  const ms = Date.now() - t
  return Math.max(0, Math.floor(ms / 86_400_000))
}

export default function Home() {
  const { t } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)
  const [summary, setSummary] = useState<HomeSummary | null>(null)
  // ALL hooks in this component must be declared above the
  // skeleton-loading early-return below (Rules of Hooks). Render 1
  // returns the skeleton; render 2 continues past it after the
  // fetches resolve. Any hook placed below the early-return runs on
  // render 2 but not render 1, causing React error #310.
  const [moodSkipped, setMoodSkipped] = useState<boolean>(() => moodIsSkippedToday())
  // Legacy values stored as '1' read as truthy via isFlagSet, so the
  // migration to localFlags is forward-compatible for already-dismissed users.
  const [coachNudgeDismissed, setCoachNudgeDismissed] = useState<boolean>(
    () => isFlagSet(COACH_NUDGE_DISMISS_KEY),
  )
  const [loadFailed, setLoadFailed] = useState(false)
  const reduce = useReducedMotion()

  const fetchHome = useCallback(() => {
    setLoadFailed(false)
    api.get<Account>('/accounts/me').then(setAccount).catch(() => setLoadFailed(true))
    api.get<HomeSummary>('/accounts/me/home-summary').then(setSummary).catch(() => setLoadFailed(true))
  }, [])

  useEffect(() => {
    fetchHome()
  }, [fetchHome])

  if (!account || !summary) {
    // Without the failure branch a network error left the skeleton up
    // forever — the first post-login page silently dead on arrival.
    if (loadFailed) {
      return (
        <PageContainer size="md" className="space-y-4">
          <p className="text-sm text-destructive" role="alert">{t('common.error')}</p>
          <Button variant="outline" size="sm" onClick={fetchHome}>
            {t('common.tryAgain')}
          </Button>
        </PageContainer>
      )
    }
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
  const hasAnyData =
    summary.career_base_filled ||
    jobsTotal > 0 ||
    summary.strategy_counts.cvs > 0 ||
    summary.strategy_counts.achievements > 0
  // The career-model strip gates on its OWN data, not hasAnyData — that
  // predicate predates the strip and excludes the coach-only Searcher
  // (sessions held, nothing else yet), exactly who the strip serves.
  const hasModelData = Object.values(summary.career_model).some((v) => v > 0)

  const moodTrend = computeMoodTrend(summary.mood.history_14d)
  const moodTrendKey: 'home.mood.weeklyTrendFlat' | 'home.mood.weeklyTrendUp' | 'home.mood.weeklyTrendDown' | null = moodTrend
    ? moodTrend.direction === 'flat'
      ? 'home.mood.weeklyTrendFlat'
      : moodTrend.direction === 'up'
      ? 'home.mood.weeklyTrendUp'
      : 'home.mood.weeklyTrendDown'
    : null

  // ── Stats foot lines ─────────────────────────────────────────────────
  const careerBaseAge = daysAgo(summary.career_base_last_edited_at)
  const careerBaseFoot =
    careerBaseAge === null
      ? null
      : careerBaseAge === 0
      ? t('home.stats.foot.editedToday')
      : t('home.stats.foot.editedDaysAgo', { count: careerBaseAge })
  const positioningFoot =
    summary.positioning_variant_names.length > 0
      ? summary.positioning_variant_names.join(' · ')
      : null
  const pipelineFoot =
    summary.pipeline_breakdown.interview > 0 || summary.pipeline_breakdown.applied > 0
      ? t('home.stats.foot.pipelineBreakdown', {
          interview: summary.pipeline_breakdown.interview,
          applied: summary.pipeline_breakdown.applied,
        })
      : null
  const topFitFoot =
    summary.top_fit_role_names.length > 0 ? summary.top_fit_role_names.join(' · ') : null

  const stats: Array<{ label: string; value: React.ReactNode; foot: string | null; href: string }> = [
    {
      label: t('home.stats.careerFoundation'),
      value: summary.career_base_filled ? t('home.stats.careerBaseReady') : t('home.stats.careerBaseEmpty'),
      foot: careerBaseFoot,
      href: '/career-base',
    },
    {
      label: t('home.stats.positioningVariants'),
      value: summary.strategy_counts.cvs,
      foot: positioningFoot,
      href: '/strategy',
    },
    {
      label: t('home.stats.pipeline'),
      value: jobsTotal,
      foot: pipelineFoot,
      href: '/board',
    },
    {
      label: t('home.stats.topFitRoles'),
      value: summary.jobs_by_tier.a,
      foot: topFitFoot,
      href: '/board',
    },
  ]

  const showReflection =
    summary.weekly_reflection.current_content === null && isWeekendUtc(new Date())

  // The coach focus tile and the first-session nudge card both point at
  // /coach; showing both stacks two near-identical CTAs on a cold start.
  // The tile wins when present — the nudge survives only for the path
  // where no coach tile is built (optimizer with an empty career base).
  const coachTileShown = tiles.some((tile) => tile.href === '/coach')
  // The onboarding checklist already carries a "meet your coach" step, so
  // suppress the standalone coach nudge while the checklist is visible.
  const checklistVisible = shouldShowChecklist(account, summary)

  return (
    <PageContainer size="md" className="space-y-8">
      <WelcomeBanner />

      <header className="flex items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="text-[11px] uppercase tracking-[0.14em] text-muted-foreground font-medium mb-2">
            {t('home.greetingMeta')}
          </p>
          <h1 className="text-2xl md:text-[28px] font-medium tracking-tight text-foreground">
            {(() => {
              // First name only ("Good morning, Jane"); fall back to the first
              // token of the full name, then a name-less greeting.
              const greetName =
                account.first_name?.trim() || account.name?.trim().split(' ')[0] || ''
              return greetName
                ? t('home.greetingWith', { greeting: t(greetingKey()), name: greetName })
                : `${t(greetingKey())}.`
            })()}
          </h1>
        </div>
        {summary.mood.history_14d.length >= 2 && (
          <div className="flex flex-col items-end gap-1 shrink-0">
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
      </header>

      <TodayFocusCard tiles={tiles} />

      {/* Getting-started checklist: resumable, intent-aware scaffolding that
          sits below the single next-action card. Self-hides when complete or
          dismissed. */}
      <OnboardingChecklist account={account} summary={summary} />

      {/* Work first, telemetry second: the mood prompt sits below the
          recommended action so it's never the page's first interactive
          element (Linear/Stripe ordering, per the calm brief). */}
      {summary.mood.today === null && !moodSkipped && (
        <MoodCheckIn onLogged={onMoodLogged} onSkip={onMoodSkip} />
      )}

      {/* Bucket A A22 — first-coach-session nudge. Shows for users who
          completed onboarding (intent_path set) but never opened the coach.
          Dismissible per device via localStorage. */}
      {account.intent_path !== '' && summary.coach_sessions_count === 0 && !coachNudgeDismissed && !coachTileShown && !checklistVisible && (
        <Card className="border-primary/30 bg-primary/5">
          <CardContent className="p-5 md:p-6 flex flex-col md:flex-row md:items-center gap-4">
            <div className="flex-1 min-w-0">
              <p className="text-[15px] font-medium text-foreground">
                {t('homeCoachNudge.title')}
              </p>
              <p className="mt-1 text-[13.5px] text-foreground/80 leading-relaxed">
                {t('homeCoachNudge.body')}
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <Button asChild size="sm">
                <Link to="/coach">{t('homeCoachNudge.cta')}</Link>
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setLocalFlag(COACH_NUDGE_DISMISS_KEY)
                  setCoachNudgeDismissed(true)
                }}
                className="text-muted-foreground hover:text-foreground"
              >
                {t('homeCoachNudge.dismiss')}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {hasAnyData && (
        <ActivityFeed items={summary.wins_this_week} />
      )}

      {hasAnyData && showReflection && (
        <WeeklyReflection
          initialContent={summary.weekly_reflection.current_content}
          lastWeekContent={summary.weekly_reflection.last_week_content}
          onSaved={onReflectionSaved}
        />
      )}

      {/* The compounding story: the career model growing over time is the
          product's stated moat (PRODUCT.md) — without this strip a 6-month
          user's Home looked identical to a 6-week user's. */}
      {hasModelData && (
        <section>
          <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground mb-3">
            {t('home.model.title')}
          </h2>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {(
              [
                { label: t('home.model.roles'), value: summary.career_model.roles, href: '/career-base' },
                { label: t('home.model.achievements'), value: summary.career_model.achievements, href: '/strategy?tab=achievements' },
                { label: t('home.model.assessments'), value: summary.career_model.assessments, href: '/personality' },
                { label: t('home.model.sessions'), value: summary.career_model.coach_sessions, href: '/coach' },
              ] as const
            ).map((item) => (
              <Link key={item.label} to={item.href} className="block h-full">
                <Card className="border-hairline shadow-xs hover:border-border-strong transition-colors h-full">
                  <CardContent className="p-4">
                    <p className="text-[11px] uppercase tracking-[0.1em] text-muted-foreground mb-1.5">
                      {item.label}
                    </p>
                    <p className="text-lg font-medium tracking-tight text-foreground tabular-nums">
                      {item.value}
                    </p>
                  </CardContent>
                </Card>
              </Link>
            ))}
          </div>
        </section>
      )}

      {hasAnyData && (
        <section>
          <header className="flex items-baseline justify-between gap-3 mb-3">
            <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
              {t('home.stats.title')}
            </h2>
            <Link
              to="/board"
              className="text-xs text-muted-foreground hover:text-primary transition-colors"
            >
              {t('home.stats.openBoard')}
            </Link>
          </header>
          <motion.div
            className="grid grid-cols-2 md:grid-cols-4 gap-4"
            {...(reduce ? {} : {
              initial: 'hidden',
              whileInView: 'show',
              viewport: { once: true, margin: '-80px' },
              variants: STAGGER_CONTAINER,
            })}
          >
            {stats.map(stat => (
              <motion.div key={stat.label} variants={reduce ? undefined : STAGGER_ITEM}>
                <Link to={stat.href} className="block h-full">
                  <Card className="border-hairline shadow-xs hover:border-border-strong transition-colors h-full">
                    <CardContent className="p-4">
                      <p className="text-[11px] uppercase tracking-[0.1em] text-muted-foreground mb-1.5">{stat.label}</p>
                      <p className="text-lg font-medium tracking-tight text-foreground">{stat.value}</p>
                      {stat.foot && (
                        <p className="mt-1 text-[11px] text-muted-foreground/80 truncate" title={stat.foot}>
                          {stat.foot}
                        </p>
                      )}
                    </CardContent>
                  </Card>
                </Link>
              </motion.div>
            ))}
          </motion.div>
        </section>
      )}
    </PageContainer>
  )
}
