import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import type { PersonalityResult, TestKind } from '../types'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useIsMobile } from '@/hooks/use-mobile'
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

// IPIP-50 Big Five — public domain, ipip.ori.org
// [text, dimension (E/A/C/N/O), reverse-scored]
const BIG5_QUESTIONS: [string, string, boolean][] = [
  // Extraversion
  ["Am the life of the party.", "E", false],
  ["Don't talk a lot.", "E", true],
  ["Feel comfortable around people.", "E", false],
  ["Keep in the background.", "E", true],
  ["Start conversations.", "E", false],
  ["Have little to say.", "E", true],
  ["Talk to a lot of different people at parties.", "E", false],
  ["Don't like to draw attention to myself.", "E", true],
  ["Don't mind being the center of attention.", "E", false],
  ["Am quiet around strangers.", "E", true],
  // Agreeableness
  ["Feel little concern for others.", "A", true],
  ["Am interested in people.", "A", false],
  ["Insult people.", "A", true],
  ["Sympathize with others' feelings.", "A", false],
  ["Am not interested in other people's problems.", "A", true],
  ["Have a soft heart.", "A", false],
  ["Am not really interested in others.", "A", true],
  ["Take time out for others.", "A", false],
  ["Feel others' emotions.", "A", false],
  ["Make people feel at ease.", "A", false],
  // Conscientiousness
  ["Am always prepared.", "C", false],
  ["Leave my belongings around.", "C", true],
  ["Pay attention to details.", "C", false],
  ["Make a mess of things.", "C", true],
  ["Get chores done right away.", "C", false],
  ["Often forget to put things back in their proper place.", "C", true],
  ["Like order.", "C", false],
  ["Shirk my duties.", "C", true],
  ["Follow a schedule.", "C", false],
  ["Am exacting in my work.", "C", false],
  // Neuroticism
  ["Get stressed out easily.", "N", false],
  ["Am relaxed most of the time.", "N", true],
  ["Worry about things.", "N", false],
  ["Seldom feel blue.", "N", true],
  ["Am easily disturbed.", "N", false],
  ["Get upset easily.", "N", false],
  ["Change my mood a lot.", "N", false],
  ["Have frequent mood swings.", "N", false],
  ["Get irritated easily.", "N", false],
  ["Often feel blue.", "N", false],
  // Openness
  ["Have a rich vocabulary.", "O", false],
  ["Have difficulty understanding abstract ideas.", "O", true],
  ["Have a vivid imagination.", "O", false],
  ["Am not interested in abstract ideas.", "O", true],
  ["Have excellent ideas.", "O", false],
  ["Do not have a good imagination.", "O", true],
  ["Am quick to understand things.", "O", false],
  ["Use difficult words.", "O", false],
  ["Spend time reflecting on things.", "O", false],
  ["Am full of ideas.", "O", false],
]

// Battery v2, Phase 1 (2026-06-06, supersedes the 2026-05-11 ADR): the
// Schwartz PVQ-21 and Spector WLCS-16 item banks were REMOVED from this
// file. The prior comments here claimed both were free for commercial
// use; primary sources say otherwise (PVQ: CC BY-NC-ND via the Schwartz
// Value Scales repository; WLCS: paulspector.com requires a fee for
// commercial use). Administering them in a paid product was outside the
// licence — stored results remain visible below via LEGACY_RESULT_DEFS,
// but the tests can no longer be taken. Replacements (O*NET Work
// Importance Profiler, IPIP work-agency scale) ship in Phase 2.

// Holland Codes (RIASEC) — public domain framework
// [text, dimension (R/I/A/S/E/C)]
const RIASEC_QUESTIONS: [string, string][] = [
  // Realistic
  ["Build or repair mechanical or electrical equipment.", "R"],
  ["Operate heavy machinery, vehicles, or technical equipment.", "R"],
  ["Work outdoors in a physical or hands-on environment.", "R"],
  ["Use tools or your hands to build or fix things.", "R"],
  ["Work with plants, animals, or natural resources.", "R"],
  ["Follow technical manuals and step-by-step procedures.", "R"],
  // Investigative
  ["Conduct scientific experiments or research studies.", "I"],
  ["Analyze data to find patterns and draw conclusions.", "I"],
  ["Study how natural, biological, or technical systems work.", "I"],
  ["Solve complex mathematical or logical problems.", "I"],
  ["Read and evaluate academic or technical literature.", "I"],
  ["Develop and test theories or conceptual models.", "I"],
  // Artistic
  ["Create original art, music, or written content.", "A"],
  ["Design visual content such as graphics, layouts, or spaces.", "A"],
  ["Perform in front of an audience (acting, music, speaking).", "A"],
  ["Work in a creative environment without rigid rules.", "A"],
  ["Express ideas through an artistic or creative medium.", "A"],
  ["Collaborate on creative, media, or storytelling projects.", "A"],
  // Social
  ["Teach or coach others to develop new skills.", "S"],
  ["Counsel or guide people through personal challenges.", "S"],
  ["Organise and lead community or volunteer activities.", "S"],
  ["Provide care in medical, social, or educational settings.", "S"],
  ["Mediate conflicts or help people resolve disagreements.", "S"],
  ["Listen to and support others through difficult situations.", "S"],
  // Enterprising
  ["Lead a team or organisation toward a goal.", "E"],
  ["Pitch ideas or sell products and services to others.", "E"],
  ["Start and run your own business or project.", "E"],
  ["Negotiate deals or influence key decision-makers.", "E"],
  ["Present ideas confidently to large groups.", "E"],
  ["Take on roles that involve visible leadership and influence.", "E"],
  // Conventional
  ["Maintain records, databases, or spreadsheets.", "C"],
  ["Follow established procedures and compliance standards.", "C"],
  ["Manage budgets, invoices, or financial documents.", "C"],
  ["Verify accuracy and check for errors in data or reports.", "C"],
  ["Implement and enforce policies or regulatory requirements.", "C"],
  ["Organise inventories, schedules, or filing systems.", "C"],
]

const BIG5_SCALE = ["Very Inaccurate", "Moderately Inaccurate", "Neutral", "Moderately Accurate", "Very Accurate"]
const RIASEC_SCALE = ["Not at all", "Slightly", "Moderately", "Quite a bit", "Very much"]

// Dimension labels + result narratives now live in the i18n locale files
// under personalityTests.tests.<kind>.dims.<dim> and .narratives.<dim>.
// Translation keys are dynamic — see ResultBars / TESTS for the lookup
// pattern (template literal + single-literal cast, per the codebase i18n
// convention in docs/04-frontend.md).

function scoreBig5(answers: Record<number, number>): Record<string, number> {
  const dims = ["E", "A", "C", "N", "O"]
  const scores: Record<string, number> = {}
  for (const dim of dims) {
    const items = BIG5_QUESTIONS.map((q, i) => ({ q, i })).filter(({ q }) => q[1] === dim)
    const sum = items.reduce((acc, { q, i }) => {
      const raw = answers[i] ?? 3
      return acc + (q[2] ? 6 - raw : raw)
    }, 0)
    // 10 items × 1–5, range 10–50 → normalize to 0–100
    scores[dim] = Math.round(((sum - 10) / 40) * 100)
  }
  return scores
}

function scoreRiasec(answers: Record<number, number>): Record<string, number> {
  const dims = ["R", "I", "A", "S", "E", "C"]
  const scores: Record<string, number> = {}
  for (const dim of dims) {
    const items = RIASEC_QUESTIONS.map((q, i) => ({ q, i })).filter(({ q }) => q[1] === dim)
    const sum = items.reduce((acc, { i }) => acc + (answers[i] ?? 3), 0)
    // 6 items × 1–5, range 6–30 → normalize to 0–100
    scores[dim] = Math.round(((sum - 6) / 24) * 100)
  }
  return scores
}

type TestDef = {
  kind: TestKind
  questions: [string, string, boolean][] | [string, string][]
  scale: string[]
  dims: string[]
  score: (answers: Record<number, number>) => Record<string, number>
  minutesEach: number
}

const TESTS: TestDef[] = [
  {
    kind: "big5",
    questions: BIG5_QUESTIONS,
    scale: BIG5_SCALE,
    dims: ["O", "C", "E", "A", "N"],
    score: scoreBig5,
    minutesEach: 8,
  },
  {
    kind: "riasec",
    questions: RIASEC_QUESTIONS,
    scale: RIASEC_SCALE,
    dims: ["R", "I", "A", "S", "E", "C"],
    score: scoreRiasec,
    minutesEach: 5,
  },
]

// Retired kinds (battery v2 Phase 1): no longer takeable — the items left
// the codebase for licensing reasons — but stored results keep rendering
// (dims drive ResultBars; the i18n dims/narratives keys are retained).
// The Reset affordance still works; POST is rejected server-side (410).
const LEGACY_RESULT_DEFS: { kind: TestKind; dims: string[] }[] = [
  { kind: "schwartz", dims: ["sd", "uni", "ben", "ach", "sti", "hed", "pow", "sec", "con", "tra"] },
  { kind: "wlcs", dims: ["external"] },
]

const PAGE_SIZE = 10

function Quiz({
  test,
  onDone,
  onBack,
}: {
  test: TestDef
  onDone: (result: PersonalityResult) => void
  onBack: () => void
}) {
  const { t } = useTranslation()
  const isMobile = useIsMobile()
  const total = test.questions.length
  const totalPages = Math.ceil(total / PAGE_SIZE)
  const [page, setPage] = useState(0)
  const [answers, setAnswers] = useState<Record<number, number>>({})
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [activeQ, setActiveQ] = useState(0)

  const pageStart = page * PAGE_SIZE
  const pageEnd = Math.min(pageStart + PAGE_SIZE, total)
  const pageQs = test.questions.slice(pageStart, pageEnd)

  const pageAnswered = pageQs.every((_, i) => answers[pageStart + i] !== undefined)
  const allAnswered = test.questions.every((_, i) => answers[i] !== undefined)

  const goTo = (p: number) => {
    setPage(p)
    setActiveQ(0)
    window.scrollTo(0, 0)
  }

  const answerActive = useCallback((val: number) => {
    const gi = pageStart + activeQ
    setAnswers((prev) => ({ ...prev, [gi]: val }))
    setActiveQ((q) => Math.min(q + 1, pageQs.length - 1))
  }, [activeQ, pageStart, pageQs.length])

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === 'INPUT' || (e.target as HTMLElement).tagName === 'TEXTAREA') return
      const n = Number(e.key)
      if (n >= 1 && n <= test.scale.length) { e.preventDefault(); answerActive(n) }
      else if (e.key === 'ArrowDown' || e.key === 'ArrowRight') { e.preventDefault(); setActiveQ((q) => Math.min(q + 1, pageQs.length - 1)) }
      else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') { e.preventDefault(); setActiveQ((q) => Math.max(q - 1, 0)) }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [answerActive, pageQs.length])

  const handleSubmit = async () => {
    const scores = test.score(answers)
    setSubmitting(true)
    setError(null)
    try {
      const result = await api.post<PersonalityResult>(`/personality/results/${test.kind}`, { scores })
      onDone(result)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('personalityTests.saveFailed'))
    } finally {
      setSubmitting(false)
    }
  }

  const answeredCount = Object.keys(answers).length

  return (
    <div className="p-6 max-w-2xl mx-auto">
      <Button variant="ghost" size="sm" onClick={onBack} className="mb-6 -ml-3 text-muted-foreground">
        {t('personalityTests.back')}
      </Button>

      <div className="mb-6">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-lg font-medium tracking-tight text-foreground">
            {t(`personalityTests.tests.${test.kind}.name` as 'personalityTests.tests.big5.name')}
          </h2>
          <span className="text-sm text-muted-foreground">
            {t('personalityTests.progress', { count: answeredCount, total })}
          </span>
        </div>
        <div className="h-1.5 bg-muted rounded overflow-hidden">
          <div
            className="h-1.5 bg-primary rounded transition-all duration-300"
            style={{ width: `${(answeredCount / total) * 100}%` }}
          />
        </div>
        <p className="text-xs text-muted-foreground mt-2">
          {t('personalityTests.pageIndicator', { current: page + 1, total: totalPages })}
        </p>
      </div>

      <p className="text-xs text-muted-foreground mb-3">
        {t('personalityTests.keyboardTip', { max: test.scale.length })}
      </p>

      <div className="space-y-4">
        {pageQs.map((q, idx) => {
          const gi = pageStart + idx
          const text = q[0]
          const isActive = idx === activeQ
          return (
            <div
              key={gi}
              onClick={() => setActiveQ(idx)}
              className={`border rounded-md p-4 cursor-pointer transition-colors shadow-xs ${
                isActive ? 'border-primary bg-accent/30 ring-2 ring-primary/40' : 'border-hairline bg-card'
              }`}
            >
              <p className="text-sm text-foreground mb-3">
                <span className="text-muted-foreground text-xs mr-2">{gi + 1}.</span>
                {text}
              </p>
              <div
                className={
                  isMobile
                    ? 'flex flex-col gap-1.5'
                    : `grid gap-1 ${test.scale.length === 6 ? 'grid-cols-6' : 'grid-cols-5'}`
                }
              >
                {test.scale.map((label, vi) => (
                  <button
                    key={vi}
                    onClick={(e) => { e.stopPropagation(); setActiveQ(idx); setAnswers((prev) => ({ ...prev, [gi]: vi + 1 })); setActiveQ((q) => Math.min(q + 1, pageQs.length - 1)) }}
                    className={`${isMobile ? 'px-3 py-2.5 text-sm text-left' : 'px-1 py-2 text-xs text-center'} rounded border leading-tight transition-colors ${
                      answers[gi] === vi + 1
                        ? 'bg-primary text-primary-foreground border-primary'
                        : 'border-hairline text-muted-foreground hover:border-primary/40 hover:text-foreground'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          )
        })}
      </div>

      <div className="flex justify-between mt-6">
        <Button variant="outline" onClick={() => goTo(page - 1)} disabled={page === 0}>
          {t('personalityTests.previous')}
        </Button>

        {page < totalPages - 1 ? (
          <Button onClick={() => goTo(page + 1)} disabled={!pageAnswered}>
            {t('personalityTests.next')}
          </Button>
        ) : (
          <Button onClick={handleSubmit} disabled={!allAnswered || submitting}>
            {submitting ? t('personalityTests.submitting') : t('personalityTests.submit')}
          </Button>
        )}
      </div>

      {error && <p className="text-sm text-destructive mt-3">{error}</p>}
    </div>
  )
}

function ResultBars({
  testKind,
  scores,
  dims,
}: {
  testKind: TestKind
  scores: Record<string, number>
  dims: string[]
}) {
  const { t } = useTranslation()
  return (
    <div className="space-y-3.5">
      <p className="text-xs italic text-muted-foreground/80 leading-snug">
        {t('personalityTests.reliabilityDisclaimer')}
      </p>
      {dims.map((dim) => {
        const score = scores[dim] ?? 0
        // High = ≥66, low = ≤33, mid otherwise. Each band has its own
        // narrative key explaining what the score MEANS in career terms.
        const band = score >= 66 ? 'high' : score <= 33 ? 'low' : 'mid'
        return (
          <div key={dim}>
            <div className="flex justify-between text-sm mb-1">
              <span className="text-foreground">
                {t(`personalityTests.tests.${testKind}.dims.${dim}` as 'personalityTests.tests.big5.dims.O')}
              </span>
              <span className="text-muted-foreground tabular-nums">{score}%</span>
            </div>
            <div className="h-2 bg-muted rounded overflow-hidden">
              <div
                className="h-2 bg-primary rounded transition-all duration-500"
                style={{ width: `${score}%` }}
              />
            </div>
            <p className="text-xs text-muted-foreground mt-1.5 leading-snug">
              {t(`personalityTests.tests.${testKind}.narratives.${dim}.${band}` as 'personalityTests.tests.big5.narratives.O.high')}
            </p>
          </div>
        )
      })}
    </div>
  )
}

export default function PersonalityTests() {
  const { t, i18n } = useTranslation()
  const [activeTest, setActiveTest] = useState<TestDef | null>(null)
  const [results, setResults] = useState<PersonalityResult[]>([])
  const [loading, setLoading] = useState(true)
  const [resetting, setResetting] = useState<string | null>(null)
  const [resetTarget, setResetTarget] = useState<string | null>(null)
  const reduce = useReducedMotion()

  useEffect(() => {
    api.get<PersonalityResult[]>('/personality/results').then((r) => {
      setResults(r)
      setLoading(false)
    })
  }, [])

  const handleDone = (result: PersonalityResult) => {
    setResults((prev) => [...prev.filter((r) => r.test_kind !== result.test_kind), result])
    setActiveTest(null)
    window.scrollTo(0, 0)
  }

  const handleResetConfirmed = async () => {
    const kind = resetTarget
    if (!kind) return
    setResetting(kind)
    setResetTarget(null)
    try {
      await api.delete(`/personality/results/${kind}`)
      setResults((prev) => prev.filter((r) => r.test_kind !== kind))
    } finally {
      setResetting(null)
    }
  }

  if (loading) {
    return (
      <PageContainer size="md" className="space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-4 w-96" />
        {[1, 2, 3, 4].map(i => <Skeleton key={i} className="h-32 w-full" />)}
      </PageContainer>
    )
  }

  if (activeTest) {
    return (
      <Quiz
        test={activeTest}
        onDone={handleDone}
        onBack={() => setActiveTest(null)}
      />
    )
  }

  return (
    <PageContainer size="md">
      <PageHeader
        title={t('personalityTests.title')}
        description={t('personalityTests.subtitle')}
        divider={false}
      />

      <motion.div
        className="grid gap-4"
        {...(reduce ? {} : {
          initial: 'hidden',
          whileInView: 'show',
          viewport: { once: true, margin: '-80px' },
          variants: STAGGER_CONTAINER,
        })}
      >
        {TESTS.map((test) => {
          const result = results.find((r) => r.test_kind === test.kind)
          return (
            <motion.div key={test.kind} variants={reduce ? undefined : STAGGER_ITEM}>
            <Card className="border-hairline shadow-xs">
              <CardContent className="p-5">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <span className="font-medium text-foreground">
                        {t(`personalityTests.tests.${test.kind}.name` as 'personalityTests.tests.big5.name')}
                      </span>
                      {result && <Badge variant="secondary">{t('personalityTests.completed')}</Badge>}
                    </div>
                    <p className="text-sm text-muted-foreground">
                      {t(`personalityTests.tests.${test.kind}.description` as 'personalityTests.tests.big5.description')}
                    </p>
                    <p className="text-xs text-muted-foreground/70 mt-1.5">
                      {t('personalityTests.testMeta', { count: test.questions.length, minutes: test.minutesEach })}
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-2 shrink-0">
                    <Button
                      size="sm"
                      onClick={() => { setActiveTest(test); window.scrollTo(0, 0) }}
                    >
                      {result ? t('personalityTests.retake') : t('personalityTests.takeTest')}
                    </Button>
                    {result && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setResetTarget(test.kind)}
                        disabled={resetting === test.kind}
                        className="text-xs h-auto py-1 text-muted-foreground hover:text-destructive"
                      >
                        {resetting === test.kind ? t('personalityTests.resetting') : t('personalityTests.reset')}
                      </Button>
                    )}
                  </div>
                </div>

                {result && (
                  <div className="mt-5 pt-4 border-t border-hairline">
                    <ResultBars testKind={test.kind} scores={result.scores} dims={test.dims} />
                    <p className="text-xs text-muted-foreground mt-3">
                      {t('personalityTests.lastTaken', { date: new Date(result.taken_at).toLocaleDateString(i18n.language, { dateStyle: 'medium' }) })}
                    </p>
                  </div>
                )}
              </CardContent>
            </Card>
            </motion.div>
          )
        })}

        {/* Legacy results: schwartz/wlcs rows saved before battery v2.
            Rendered read-only (badge + bars + reset) — the instruments
            can no longer be administered. Phase 2 adds the "retake with
            the updated test" CTA mapping legacy kinds to their
            replacements (schwartz→wip, wlcs→work_agency). */}
        {LEGACY_RESULT_DEFS.map(({ kind, dims }) => {
          const result = results.find((r) => r.test_kind === kind)
          if (!result) return null
          return (
            <motion.div key={kind} variants={reduce ? undefined : STAGGER_ITEM}>
            <Card className="border-hairline shadow-xs">
              <CardContent className="p-5">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <span className="font-medium text-foreground">
                        {t(`personalityTests.tests.${kind}.name` as 'personalityTests.tests.big5.name')}
                      </span>
                      <Badge variant="outline">{t('personalityTests.legacyBadge')}</Badge>
                    </div>
                    <p className="text-sm text-muted-foreground">
                      {t('personalityTests.legacyExplainer')}
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-2 shrink-0">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setResetTarget(kind)}
                      disabled={resetting === kind}
                      className="text-xs h-auto py-1 text-muted-foreground hover:text-destructive"
                    >
                      {resetting === kind ? t('personalityTests.resetting') : t('personalityTests.reset')}
                    </Button>
                  </div>
                </div>
                <div className="mt-5 pt-4 border-t border-hairline">
                  <ResultBars testKind={kind} scores={result.scores} dims={dims} />
                  <p className="text-xs text-muted-foreground mt-3">
                    {t('personalityTests.lastTaken', { date: new Date(result.taken_at).toLocaleDateString(i18n.language, { dateStyle: 'medium' }) })}
                  </p>
                </div>
              </CardContent>
            </Card>
            </motion.div>
          )
        })}
      </motion.div>

      <AlertDialog open={resetTarget !== null} onOpenChange={(open) => { if (!open) setResetTarget(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('personalityTests.reset')}</AlertDialogTitle>
            <AlertDialogDescription>{t('personalityTests.resetConfirm')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleResetConfirmed}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              {t('personalityTests.reset')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </PageContainer>
  )
}
