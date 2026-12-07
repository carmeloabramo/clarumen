import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { Link } from 'react-router-dom'
import { ChevronDown } from 'lucide-react'
import { api, coachLinkApi } from '../api'
import { Account, CoachLink } from '../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Collapsible, CollapsibleTrigger, CollapsibleContent } from '@/components/ui/collapsible'
import { getLocalFlag, setLocalFlag } from '@/lib/localFlags'
import { cn } from '@/lib/utils'
import MoodCheckIn from '../components/home/MoodCheckIn'
import MoodSparkline from '../components/home/MoodSparkline'
import ActivityFeed from '../components/home/ActivityFeed'
import WeeklyReflection from '../components/home/WeeklyReflection'
import OnboardingChecklist, { shouldShowChecklist } from '../components/home/OnboardingChecklist'
import JourneyStrip from '../components/home/JourneyStrip'
import CoachActions from '../components/home/CoachActions'
import OpenLoops, { type NextStep, type OpenCommitment, type PendingOutcome } from '../components/home/OpenLoops'
import AllowanceNotice, { type AiAllowance } from '../components/home/AllowanceNotice'
import { useSurfaceView } from '../hooks/useSurfaceView'
import { pendingInvites } from '@/lib/practice'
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
  // Plan Step 1 (2026-09-06): open commitments (max 3, consent-gated) and
  // closed/offer roles with no outcome yet (30 days, max 5).
  open_commitments: OpenCommitment[]
  pending_outcomes: PendingOutcome[]
  next_steps?: NextStep[]
  // Paid/comp 30-day allowance, only once it is running low (0283).
  ai_allowance?: AiAllowance | null
}

function greetingKey(): 'home.greetingMorning' | 'home.greetingAfternoon' | 'home.greetingEvening' {
  const h = new Date().getHours()
  if (h < 12) return 'home.greetingMorning'
  if (h < 17) return 'home.greetingAfternoon'
  return 'home.greetingEvening'
}

const MOOD_SKIP_KEY = 'clarumen_mood_skipped_at'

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

type SecondaryTile = { label: string; sub: string; href: string }

type CoachHeroData = {
  label: string
  sub: string
  /** Where the hero card links. Previously hardcoded to /coach in the JSX,
   * which sent fallback heroes (e.g. "Build your Career Base") to the wrong
   * page. */
  href: string
  secondaryTiles: SecondaryTile[]
}

/**
 * Splits tiles into a coach hero (always /coach) and the remaining secondary
 * tiles. If no coach tile exists in the pre-ranked list, falls back to the
 * first tile as hero so the section is never empty.
 */
function buildCoachHero(account: Account, summary: HomeSummary, t: TFunction): CoachHeroData {
  const allTiles: SecondaryTile[] = []

  if (!summary.career_base_filled) {
    allTiles.push({
      label: t('home.actions.buildCareerBase'),
      sub: t('home.actions.buildCareerBaseSub'),
      href: '/career-base',
    })
  }

  // Coach tile — always included so the hero always has a coach CTA.
  const coachTile: SecondaryTile = summary.open_coach_session_id
    ? {
        label: t('home.actions.resumeCoach'),
        sub: t('home.actions.resumeCoachSub'),
        href: '/coach',
      }
    : {
        label: t('home.actions.startCoach'),
        sub: t('home.actions.startCoachSub'),
        href: '/coach',
      }

  if (summary.career_base_filled) {
    allTiles.push({
      label: t('home.actions.logAchievement'),
      sub: t('home.actions.logAchievementSub'),
      href: '/strategy',
    })
  }

  // No career_base_filled gate: assessments are standalone quizzes that
  // sharpen the coach regardless of base state. The old gate made this tile
  // mathematically unreachable for the empty-base Searcher (the state
  // onboarding creates) — [buildCareerBase, addFirstJob] filled both
  // secondary slots before this tile could ever exist.
  if (summary.career_model.assessments === 0) {
    allTiles.push({
      label: t('home.actions.takeAssessment'),
      sub: t('home.actions.takeAssessmentSub'),
      href: '/career-base?tab=how',
    })
  }

  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  allTiles.push(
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

  // Coach is always hero — secondary tiles are the non-coach actions, capped at 2
  const secondary = allTiles.slice(0, 2)

  // Suppress coach tile from secondary (it's the hero)
  const secondaryFiltered = secondary.filter((tile) => tile.href !== '/coach')

  // Un-onboarded account with no activity yet: the honest next step is
  // choosing a starting path, not the optimizer's first move. An invitation
  // here (plus the checklist's matching step) rescues users who fell through
  // the 15-minute is_new_account window in VerifyMagicLink — without the
  // forced-redirect-on-login behavior Phase 1.8 deliberately removed.
  if (
    account.intent_path === '' &&
    !summary.career_base_filled &&
    summary.coach_sessions_count === 0
  ) {
    return {
      label: t('home.actions.choosePath'),
      sub: t('home.actions.choosePathSub'),
      href: '/onboarding',
      secondaryTiles: [],
    }
  }

  // For accounts that are pre-onboarding (no intent_path), only show coach
  // if the career base is filled or they're a searcher.
  const showCoach =
    account.intent_path === 'searcher' ||
    summary.career_base_filled ||
    summary.coach_sessions_count > 0

  if (!showCoach) {
    // No coach CTA yet; fall back to first tile as hero
    const [hero, ...rest] = allTiles
    if (!hero) {
      return { label: coachTile.label, sub: coachTile.sub, href: '/coach', secondaryTiles: [] }
    }
    return { label: hero.label, sub: hero.sub, href: hero.href, secondaryTiles: rest.slice(0, 2) }
  }

  return {
    label: coachTile.label,
    sub: coachTile.sub,
    href: '/coach',
    secondaryTiles: secondaryFiltered,
  }
}

function isWeekendUtc(d: Date): boolean {
  const day = d.getUTCDay()
  return day === 6 || day === 0
}

function daysAgo(iso: string | null): number | null {
  if (!iso) return null
  const t = new Date(iso).getTime()
  if (isNaN(t)) return null
  const ms = Date.now() - t
  return Math.max(0, Math.floor(ms / 86_400_000))
}

export default function Home() {
  const { t } = useTranslation()
  useSurfaceView('home')
  const [account, setAccount] = useState<Account | null>(null)
  const [summary, setSummary] = useState<HomeSummary | null>(null)
  // ALL hooks in this component must be declared above the
  // skeleton-loading early-return below (Rules of Hooks).
  const [moodSkipped, setMoodSkipped] = useState<boolean>(() => moodIsSkippedToday())
  const [reflectOpen, setReflectOpen] = useState(false)
  const [loadFailed, setLoadFailed] = useState(false)
  // Pending human-coach invitations. Optional extra: a failure here must
  // never touch loadFailed, so it just leaves the banner out.
  const [coachInvites, setCoachInvites] = useState<CoachLink[]>([])
  const reduce = useReducedMotion()

  const fetchHome = useCallback(() => {
    setLoadFailed(false)
    api.get<Account>('/accounts/me').then(setAccount).catch(() => setLoadFailed(true))
    api.get<HomeSummary>('/accounts/me/home-summary').then(setSummary).catch(() => setLoadFailed(true))
  }, [])

  useEffect(() => {
    fetchHome()
  }, [fetchHome])

  useEffect(() => {
    let ignore = false
    coachLinkApi
      .list()
      .then((l) => { if (!ignore) setCoachInvites(pendingInvites(l)) })
      .catch(() => undefined)
    return () => { ignore = true }
  }, [])

  if (!account || !summary) {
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

  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  const hasAnyData =
    summary.career_base_filled ||
    jobsTotal > 0 ||
    summary.strategy_counts.cvs > 0 ||
    summary.strategy_counts.achievements > 0
  const hasModelData = Object.values(summary.career_model).some((v) => v > 0)

  const moodTrend = computeMoodTrend(summary.mood.history_14d)
  const moodTrendKey: 'home.mood.weeklyTrendFlat' | 'home.mood.weeklyTrendUp' | 'home.mood.weeklyTrendDown' | null = moodTrend
    ? moodTrend.direction === 'flat'
      ? 'home.mood.weeklyTrendFlat'
      : moodTrend.direction === 'up'
      ? 'home.mood.weeklyTrendUp'
      : 'home.mood.weeklyTrendDown'
    : null

  // ── Stats strip (single compact 4-stat grid) ─────────────────────────────
  const careerBaseAge = daysAgo(summary.career_base_last_edited_at)
  const careerBaseFoot =
    careerBaseAge === null
      ? null
      : careerBaseAge === 0
      ? t('home.stats.foot.editedToday')
      : t('home.stats.foot.editedDaysAgo', { count: careerBaseAge })
  // Coaching/strategy progress — the compounding-coaching story, not job-search
  // volume. Each number deep-links to where the user builds it. Slice C:
  // `ok` marks genuinely completed states (the status vocabulary) — claimed
  // only where the data honestly supports it.
  const ASSESSMENT_KINDS_TOTAL = 4
  const stats: Array<{
    label: string
    value: React.ReactNode
    foot: string | null
    href: string
    ok?: boolean
  }> = [
    {
      label: t('home.model.sessions'),
      value: summary.career_model.coach_sessions,
      foot: null,
      href: '/coach',
    },
    {
      label: t('home.model.achievements'),
      value: summary.career_model.achievements,
      foot: null,
      href: '/strategy',
    },
    {
      label: t('home.model.assessments'),
      value: summary.career_model.assessments,
      foot:
        summary.career_model.assessments >= ASSESSMENT_KINDS_TOTAL
          ? t('home.stats.allComplete')
          : null,
      href: '/career-base?tab=how',
      ok: summary.career_model.assessments >= ASSESSMENT_KINDS_TOTAL,
    },
    {
      label: t('home.stats.careerFoundation'),
      value: summary.career_base_filled ? t('home.stats.careerBaseReady') : t('home.stats.careerBaseEmpty'),
      foot: careerBaseFoot,
      href: '/career-base',
      ok: summary.career_base_filled,
    },
  ]

  // Zero is never a stat (2026-09-06, plan Step 0b): a count of 0 renders as
  // an accusation, so count tiles hide until they have something to count.
  // Career foundation is a state (Ready / Empty), not a count — it always
  // shows. The strip itself is still gated on hasAnyData || hasModelData.
  const visibleStats = stats.filter((s) => typeof s.value !== 'number' || s.value > 0)
  const statsGridCols =
    visibleStats.length >= 4
      ? 'md:grid-cols-4'
      : visibleStats.length === 3
      ? 'md:grid-cols-3'
      : 'md:grid-cols-2'

  const showReflection =
    summary.weekly_reflection.current_content === null && isWeekendUtc(new Date())

  const checklistVisible = shouldShowChecklist(account, summary)
  const coachHero = buildCoachHero(account, summary, t)

  // Determine whether MoodCheckIn should show inside the collapsible
  const showMoodCheckIn = summary.mood.today === null && !moodSkipped
  // The reflect section has something to show if any reflective widget is active
  const hasReflectContent =
    showMoodCheckIn ||
    hasAnyData ||
    (hasAnyData && showReflection) ||
    summary.mood.history_14d.length >= 2

  return (
    <PageContainer size="md" className="space-y-8">
      {/* 1. The greeting — the app's one display moment (Slice C). Set
          directly on the canvas, no box: the single anchor that lets
          everything around it stay quiet. */}
      <header>
        <p className="eyebrow mb-2">
          {t('home.greetingMeta')}
        </p>
        <h1 className="t-display text-foreground">
          {(() => {
            const greetName =
              account.first_name?.trim() || account.name?.trim().split(' ')[0] || ''
            return greetName
              ? t('home.greetingWith', { greeting: t(greetingKey()), name: greetName })
              : `${t(greetingKey())}.`
          })()}
        </h1>
      </header>

      {/* Human-coach invitation — quiet, dismiss-less: it goes away once the
          invitation is answered in Settings. Only rendered when one exists. */}
      {coachInvites.length > 0 && (
        <section aria-label={t('myCoach.title')}>
          <Card>
            <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
              <p className="min-w-0 break-words text-sm text-foreground">
                {t('myCoach.banner', { name: coachInvites[0].coach_name })}
              </p>
              <Button asChild variant="outline" size="sm" className="shrink-0 self-start sm:self-auto">
                <Link to="/settings#my-coach">{t('myCoach.bannerCta')}</Link>
              </Button>
            </CardContent>
          </Card>
        </section>
      )}

      {/* 2. The next step — one dominant white sheet on the canvas (Slice C:
          replaces the bordered sage-wash whisper; the sheet's elevation is
          the emphasis, sage is spent only on the action). */}
      <section>
        <Link
          to={coachHero.href}
          className="group block rounded-lg bg-card shadow-xs p-6 md:p-7 hover:shadow-sm transition-shadow"
          aria-label={coachHero.label}
        >
          <span className="inline-flex items-center rounded-full bg-accent px-2.5 py-1 text-xs font-semibold text-accent-foreground">
            {t('home.todayFocus.title')}
          </span>
          <p className="t-cardhead text-foreground mt-3">{coachHero.label}</p>
          <p className="mt-1.5 text-sm text-muted-foreground max-w-[58ch]">{coachHero.sub}</p>
          <div className="mt-5">
            {/* Short CTA — the pill previously repeated coachHero.label,
                rendering the same sentence twice inside one link. */}
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground group-hover:bg-primary/90 transition-colors">
              {t('home.todayFocus.cta')} <span aria-hidden>→</span>
            </span>
          </div>
        </Link>

        {/* One next-step authority: while the checklist is on screen it IS the
            "also worth doing" list (data-derived, ordered), so the inline
            secondary links are suppressed — previously the two widgets gave
            different answers to "what's next" stacked one above the other. */}
        {coachHero.secondaryTiles.length > 0 && !checklistVisible && (
          <p className="mt-3 text-[13px] leading-relaxed">
            <span className="text-muted-foreground">{t('home.todayFocus.also')}</span>{' '}
            {coachHero.secondaryTiles.map((tile, i) => (
              <span key={tile.href + tile.label}>
                <Link
                  to={tile.href}
                  className="text-foreground/80 underline underline-offset-2 decoration-muted-foreground/40 hover:text-primary hover:decoration-primary transition-colors"
                >
                  {tile.label}
                </Link>
                {i < coachHero.secondaryTiles.length - 1 && (
                  <span className="text-muted-foreground"> · </span>
                )}
              </span>
            ))}
          </p>
        )}
      </section>

      {/* 2b. Open loops (plan Step 1): the coach's check-in and the roles
          waiting for an outcome, one tap each. Renders nothing when empty. */}
      <AllowanceNotice allowance={summary.ai_allowance} />

      <OpenLoops commitments={summary.open_commitments ?? []} outcomes={summary.pending_outcomes ?? []} nextSteps={summary.next_steps ?? []} />

      {/* 2c. Next steps set by the user's human coach — separate from the AI
          coach's commitment above. Fails silent; empty renders nothing. */}
      <CoachActions />

      {/* 3. First-run only: onboarding checklist + the 7-stage map.
          The JourneyStrip is deliberately gated to first-run (P2): it's
          orientation for users still forming a mental model; a permanent
          7-link row would work against Home's calm for everyone else.
          The /programs page carries it permanently. */}
      {checklistVisible && (
        <>
          <OnboardingChecklist account={account} summary={summary} />
          <JourneyStrip />
        </>
      )}

      {/* 4. Single compact progress strip. Slice C: real section title
          (17/600, not an 11px eyebrow), display numerals, ok-status
          footers where a state is genuinely complete. */}
      {(hasAnyData || hasModelData) && (
        <section>
          <header className="mb-4">
            <h2 className="t-section text-foreground">
              {t('home.model.title')}
            </h2>
          </header>
          <motion.div
            className={cn('grid grid-cols-2 gap-4', statsGridCols)}
            {...(reduce ? {} : {
              initial: 'hidden',
              whileInView: 'show',
              viewport: { once: true, margin: '-80px' },
              variants: STAGGER_CONTAINER,
            })}
          >
            {visibleStats.map(stat => (
              <motion.div key={stat.label} variants={reduce ? undefined : STAGGER_ITEM}>
                <Link to={stat.href} className="block h-full">
                  <Card className="shadow-xs border-0 hover:shadow-sm transition-shadow h-full">
                    <CardContent className="p-4">
                      <p className="eyebrow mb-2">{stat.label}</p>
                      <p className="text-[26px] font-bold tracking-tight tabular-nums leading-none text-foreground">
                        {stat.value}
                      </p>
                      {stat.foot && (
                        <p
                          className={cn(
                            'mt-2 text-xs truncate',
                            stat.ok
                              ? 'inline-flex items-center rounded-full bg-ok-tint px-2 py-0.5 font-semibold text-ok'
                              : 'text-faint',
                          )}
                          title={stat.foot}
                        >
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

      {/* 5. Reflect section — mood, activity, reflection collapsed by default */}
      {hasReflectContent && (
        <Collapsible open={reflectOpen} onOpenChange={setReflectOpen}>
          <CollapsibleTrigger asChild>
            <button
              type="button"
              className="eyebrow flex w-full items-center justify-between gap-3 hover:text-foreground transition-colors"
              aria-expanded={reflectOpen}
            >
              <span>{t('home.reflect.title')}</span>
              <ChevronDown
                className={`h-3.5 w-3.5 shrink-0 transition-transform duration-200 ${reflectOpen ? 'rotate-180' : ''}`}
                aria-hidden
              />
            </button>
          </CollapsibleTrigger>
          <CollapsibleContent className="space-y-6 mt-4">
            {summary.mood.history_14d.length >= 2 && (
              <div className="flex items-center gap-3">
                <MoodSparkline points={summary.mood.history_14d} />
                {moodTrendKey && (
                  <p
                    className="text-[11px] text-faint tabular-nums"
                    aria-live="polite"
                  >
                    {t(moodTrendKey)}
                  </p>
                )}
              </div>
            )}

            {showMoodCheckIn && (
              <MoodCheckIn
                onLogged={onMoodLogged}
                onSkip={onMoodSkip}
                consented={account.mood_tracking_consent}
                onConsentGranted={() =>
                  setAccount((prev) => (prev ? { ...prev, mood_tracking_consent: true } : prev))
                }
              />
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
          </CollapsibleContent>
        </Collapsible>
      )}
    </PageContainer>
  )
}
