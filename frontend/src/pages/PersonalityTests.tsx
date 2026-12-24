import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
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
import { useSurfaceView } from '../hooks/useSurfaceView'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { motion, useReducedMotion, type Variants } from 'framer-motion'
import { formatDate } from '@/lib/formatDate'
import OtherTestResultsCard from '../components/OtherTestResultsCard'
import TestNextSteps from '../components/TestNextSteps'
import { bandOf } from '@/lib/testNextSteps'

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
// Scoring metadata [dim (E/A/C/N/O), reverse]; item text in i18n
// (personalityTests.tests.big5.items).
const BIG5_META: [string, boolean][] = [
  ["E", false],
  ["E", true],
  ["E", false],
  ["E", true],
  ["E", false],
  ["E", true],
  ["E", false],
  ["E", true],
  ["E", false],
  ["E", true],
  ["A", true],
  ["A", false],
  ["A", true],
  ["A", false],
  ["A", true],
  ["A", false],
  ["A", true],
  ["A", false],
  ["A", false],
  ["A", false],
  ["C", false],
  ["C", true],
  ["C", false],
  ["C", true],
  ["C", false],
  ["C", true],
  ["C", false],
  ["C", true],
  ["C", false],
  ["C", false],
  ["N", false],
  ["N", true],
  ["N", false],
  ["N", true],
  ["N", false],
  ["N", false],
  ["N", false],
  ["N", false],
  ["N", false],
  ["N", false],
  ["O", false],
  ["O", true],
  ["O", false],
  ["O", true],
  ["O", false],
  ["O", true],
  ["O", false],
  ["O", false],
  ["O", false],
  ["O", false],
]

// IPIP-NEO-120 (Johnson, 2014) — deep trait profile, public domain.
// Items + facet keys + reverse-keying taken verbatim from the official
// IPIP-NEO-ItemKey.xls in Johnson's OSF scoring-key repository
// (https://osf.io/ycvdk/, file osf.io/download/yk3fd/), the 120-item
// Short# subset of the IPIP-NEO-300. Citation: Johnson, J. A. (2014).
// Measuring thirty facets of the Five Factor Model with a 120-item
// public domain inventory. J. of Research in Personality, 51, 78-89.
// 30 facets x 4 items; facet key O1..N6; domain = mean of its 6 facets.
// Scoring metadata [facet key, reverse]; item text in i18n
// (personalityTests.tests.big5.deepItems).
const BIG5_DEEP_META: [string, boolean][] = [
  ["N1", false],
  ["E1", false],
  ["O1", false],
  ["A1", false],
  ["C1", false],
  ["N2", false],
  ["E2", false],
  ["O2", false],
  ["A2", true],
  ["C2", false],
  ["N3", false],
  ["E3", false],
  ["O3", false],
  ["A3", false],
  ["C3", false],
  ["N4", false],
  ["E4", false],
  ["O4", false],
  ["A4", true],
  ["C4", false],
  ["N5", false],
  ["E5", false],
  ["O5", false],
  ["A5", true],
  ["C5", false],
  ["N6", false],
  ["E6", false],
  ["O6", false],
  ["A6", false],
  ["C6", true],
  ["N1", false],
  ["E1", false],
  ["O1", false],
  ["A1", false],
  ["C1", false],
  ["N2", false],
  ["E2", false],
  ["O2", false],
  ["A2", true],
  ["C2", true],
  ["N3", false],
  ["E3", false],
  ["O3", false],
  ["A3", false],
  ["C3", false],
  ["N4", false],
  ["E4", false],
  ["O4", true],
  ["A4", true],
  ["C4", false],
  ["N5", true],
  ["E5", false],
  ["O5", true],
  ["A5", true],
  ["C5", false],
  ["N6", false],
  ["E6", false],
  ["O6", false],
  ["A6", false],
  ["C6", true],
  ["N1", false],
  ["E1", true],
  ["O1", false],
  ["A1", false],
  ["C1", false],
  ["N2", false],
  ["E2", true],
  ["O2", true],
  ["A2", true],
  ["C2", true],
  ["N3", false],
  ["E3", false],
  ["O3", true],
  ["A3", true],
  ["C3", true],
  ["N4", false],
  ["E4", false],
  ["O4", true],
  ["A4", true],
  ["C4", true],
  ["N5", true],
  ["E5", false],
  ["O5", true],
  ["A5", true],
  ["C5", true],
  ["N6", false],
  ["E6", false],
  ["O6", true],
  ["A6", true],
  ["C6", true],
  ["N1", false],
  ["E1", true],
  ["O1", false],
  ["A1", true],
  ["C1", false],
  ["N2", true],
  ["E2", true],
  ["O2", true],
  ["A2", true],
  ["C2", true],
  ["N3", true],
  ["E3", true],
  ["O3", true],
  ["A3", true],
  ["C3", true],
  ["N4", true],
  ["E4", true],
  ["O4", true],
  ["A4", true],
  ["C4", true],
  ["N5", true],
  ["E5", false],
  ["O5", true],
  ["A5", true],
  ["C5", true],
  ["N6", true],
  ["E6", false],
  ["O6", true],
  ["A6", true],
  ["C6", true],
]

// Render/score order for the 30 facets (grouped by domain).
const BIG5_FACETS = [
  "O1", "O2", "O3", "O4", "O5", "O6",
  "C1", "C2", "C3", "C4", "C5", "C6",
  "E1", "E2", "E3", "E4", "E5", "E6",
  "A1", "A2", "A3", "A4", "A5", "A6",
  "N1", "N2", "N3", "N4", "N5", "N6",
]

// Battery v2, Phase 1 (2026-06-06, supersedes the 2026-05-11 ADR): the
// Schwartz PVQ-21 and Spector WLCS-16 item banks were REMOVED from this
// file. The prior comments here claimed both were free for commercial
// use; primary sources say otherwise (PVQ: CC BY-NC-ND via the Schwartz
// Value Scales repository; WLCS: paulspector.com requires a fee for
// commercial use). Administering them in a paid product was outside the
// licence. Stored rows were dropped in migration 0145 (single-user
// product, no legacy display needed). Replacements: O*NET Work
// Importance Profiler (wip) + IPIP work-agency scale (work_agency).

// O*NET Mini Interest Profiler (Mini-IP) — 30 items, CC BY 4.0.
// Items verbatim from Rounds, Wee, Cao, Song & Lewis (2016), "Development
// of an O*NET Mini Interest Profiler (Mini-IP) for Mobile Devices:
// Psychometric Characteristics", Tables 7a-7f (bolded = Mini-IP selection),
// https://www.onetcenter.org/dl_files/Mini-IP.pdf — validation alphas
// .74-.81 per scale. Replaces the previous 36 self-written items (battery
// v2 Phase 2): same six Holland dimensions, published validity.
// O*NET™ is a trademark of the U.S. Department of Labor, Employment and
// Training Administration. This product includes information from the
// O*NET Career Exploration Tools.
// Scoring metadata: dim (R/I/A/S/E/C) per item; item text in i18n
// (personalityTests.tests.riasec.items).
const RIASEC_META: string[] = ["R", "R", "R", "R", "R", "I", "I", "I", "I", "I", "A", "A", "A", "A", "A", "S", "S", "S", "S", "S", "E", "E", "E", "E", "E", "C", "C", "C", "C", "C"]

// O*NET Work Importance Locator/Profiler work-need statements — 20 items,
// CC BY 4.0, verbatim from the archived WIL value cards (cards A-T),
// https://www.onetcenter.org/dl_files/WIL_zips/WIL-Cards-deskv.pdf
// Letter→value key verified against the WIL Score Report structure
// (https://www.onetcenter.org/dl_files/WIL_zips/WIL-SR-deskp.pdf:
// per-value scores range 6-30; Achievement = 2 cards ×3, four values =
// 3 cards ×2, Working Conditions = 6 cards ×1 — sums to exactly these 20)
// and the six value definitions on its page 2. The original is a card
// sort; we administer the same statements on an importance rating scale
// (format adaptation; flagged for the O*NET developer agreement in the
// battery-v2 ADR). MIQ / Theory of Work Adjustment lineage.
// Scoring metadata: value key per item; statement text + stem in i18n
// (personalityTests.tests.wip.items / .stem).

const WIP_META: string[] = ["ach", "sup", "wc", "rec", "rec", "ach", "wc", "rel", "ind", "wc", "rel", "rec", "ind", "wc", "rel", "sup", "sup", "wc", "wc", "ind"]

// IPIP Self-Efficacy scale (NEO facet C1 analog) — 10 items, public
// domain, verbatim with keying from https://ipip.ori.org/newNEOFacetsKey.htm
// (alpha = .78). Battery v2's work-agency slot: self-efficacy-forward
// successor to the retired WLCS — measures "I can execute and influence
// outcomes" rather than the deficit-framed external-locus construct the
// 2026-05-16 audit already had to soften at render time.
// RELATIONSHIP TO THE DEEP PROFILE (2026-06-06 postmortem): this scale
// and the IPIP-NEO-120's C1 facet draw from the same item pool and share
// 4 verbatim items — they measure the same construct. The backend
// suppresses the standalone work_agency context line when deep facets
// exist (C1 carries the signal); taking both tests is harmless but
// redundant.
// Scoring metadata: reverse flag per item (dim is always "se"); item text
// in i18n (personalityTests.tests.work_agency.items).
const AGENCY_META: boolean[] = [false, false, false, false, false, false, true, true, true, true]

// Answer scales (accuracy / like-dislike / importance) now live in i18n
// under personalityTests.scales.* — selected per test via TestDef.scaleKey.

// Dimension labels + result narratives now live in the i18n locale files
// under personalityTests.tests.<kind>.dims.<dim> and .narratives.<dim>.
// Translation keys are dynamic — see ResultBars / TESTS for the lookup
// pattern (template literal + single-literal cast, per the codebase i18n
// convention in docs/04-frontend.md).

function scoreBig5(answers: Record<number, number>): Record<string, number> {
  const dims = ["E", "A", "C", "N", "O"]
  const scores: Record<string, number> = {}
  for (const dim of dims) {
    const idx = BIG5_META.map((m, i) => ({ m, i })).filter(({ m }) => m[0] === dim)
    const sum = idx.reduce((acc, { m, i }) => {
      const raw = answers[i] ?? 3
      return acc + (m[1] ? 6 - raw : raw)
    }, 0)
    // 10 items × 1–5, range 10–50 → normalize to 0–100
    scores[dim] = Math.round(((sum - 10) / 40) * 100)
  }
  return scores
}

function scoreBig5Deep(answers: Record<number, number>): Record<string, number> {
  // Per-facet: 4 items × 1–5, range 4–20 → 0–100. Domain = mean of its
  // six facets. Returns 35 flat keys ({O,C,E,A,N} + O1..N6) — flat so
  // the ScoresIn dict[str, float] contract and every existing OCEAN
  // consumer keep working; facet-key presence marks a deep result.
  const scores: Record<string, number> = {}
  for (const facet of BIG5_FACETS) {
    const idx = BIG5_DEEP_META.map((m, i) => ({ m, i })).filter(({ m }) => m[0] === facet)
    const sum = idx.reduce((acc, { m, i }) => {
      const raw = answers[i] ?? 3
      return acc + (m[1] ? 6 - raw : raw)
    }, 0)
    scores[facet] = Math.round(((sum - 4) / 16) * 100)
  }
  for (const dom of ["O", "C", "E", "A", "N"]) {
    const facets = BIG5_FACETS.filter((f) => f[0] === dom)
    scores[dom] = Math.round(facets.reduce((acc, f) => acc + scores[f], 0) / facets.length)
  }
  return scores
}

function scoreRiasec(answers: Record<number, number>): Record<string, number> {
  const dims = ["R", "I", "A", "S", "E", "C"]
  const scores: Record<string, number> = {}
  for (const dim of dims) {
    const idx = RIASEC_META.map((d, i) => ({ d, i })).filter(({ d }) => d === dim)
    const sum = idx.reduce((acc, { i }) => acc + (answers[i] ?? 3), 0)
    // Mini-IP: 5 items × 1–5, range 5–25 → normalize to 0–100
    scores[dim] = Math.round(((sum - 5) / 20) * 100)
  }
  return scores
}

function scoreWip(answers: Record<number, number>): Record<string, number> {
  const dims = ["ach", "ind", "rec", "rel", "sup", "wc"]
  const scores: Record<string, number> = {}
  for (const dim of dims) {
    const idx = WIP_META.map((d, i) => ({ d, i })).filter(({ d }) => d === dim)
    const avg = idx.reduce((acc, { i }) => acc + (answers[i] ?? 3), 0) / idx.length
    // Per-value item counts differ (2-6) — average, then 1–5 → 0–100.
    // Known measurement limitation (2026-06-06 postmortem): the WIL card
    // distribution gives Achievement only 2 items, so `ach` has markedly
    // lower reliability than the 6-item `wc` under rating administration.
    // Read ach swings between sittings with that in mind.
    scores[dim] = Math.round(((avg - 1) / 4) * 100)
  }
  return scores
}

function scoreAgency(answers: Record<number, number>): Record<string, number> {
  let sum = 0
  for (let i = 0; i < AGENCY_META.length; i++) {
    const raw = answers[i] ?? 3
    sum += AGENCY_META[i] ? 6 - raw : raw
  }
  // 10 items × 1–5, range 10–50 → 0–100; higher = stronger work
  // self-efficacy (positive framing by construction).
  return { se: Math.round(((sum - 10) / 40) * 100) }
}

type TestDef = {
  kind: TestKind
  /** Item count — drives paging/progress; the text lives in i18n under
   * personalityTests.tests.<kind>.<itemsKey>, index-locked to the scoring
   * metadata consts (BIG5_META etc.). */
  count: number
  itemsKey: 'items' | 'deepItems'
  scaleKey: 'accuracy' | 'likeDislike' | 'importance'
  dims: string[]
  score: (answers: Record<number, number>) => Record<string, number>
  minutesEach: number
  /** WIP items complete an instruction stem shown above them
   * (personalityTests.tests.wip.stem). */
  hasStem?: boolean
  /** Optional long-form variant of the same kind (IPIP-NEO-120 deep
   * profile on big5) — surfaced as a secondary action on the card.
   * Omit closes the type against variant chains (a deep variant cannot
   * itself carry a deep variant). */
  deepVariant?: Omit<TestDef, 'deepVariant'>
}

// IPIP-NEO-120 deep profile — same `big5` kind, latest sitting wins.
const BIG5_DEEP_DEF: Omit<TestDef, 'deepVariant'> = {
  kind: "big5",
  count: 120,
  itemsKey: "deepItems",
  scaleKey: "accuracy",
  dims: ["O", "C", "E", "A", "N"],
  score: scoreBig5Deep,
  minutesEach: 15,
}

const TESTS: TestDef[] = [
  {
    kind: "big5",
    count: 50,
    itemsKey: "items",
    scaleKey: "accuracy",
    dims: ["O", "C", "E", "A", "N"],
    score: scoreBig5,
    minutesEach: 8,
    deepVariant: BIG5_DEEP_DEF,
  },
  {
    kind: "riasec",
    count: 30,
    itemsKey: "items",
    scaleKey: "likeDislike",
    dims: ["R", "I", "A", "S", "E", "C"],
    score: scoreRiasec,
    minutesEach: 4,
  },
  {
    kind: "wip",
    count: 20,
    itemsKey: "items",
    scaleKey: "importance",
    hasStem: true,
    dims: ["ach", "ind", "rec", "rel", "sup", "wc"],
    score: scoreWip,
    minutesEach: 3,
  },
  {
    kind: "work_agency",
    count: 10,
    itemsKey: "items",
    scaleKey: "accuracy",
    dims: ["se"],
    score: scoreAgency,
    minutesEach: 2,
  },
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
  // Item text + answer scale live in i18n (index-locked to the scoring
  // metadata consts); fallbackLng='en' backfills any untranslated locale.
  const items = t(`personalityTests.tests.${test.kind}.${test.itemsKey}` as 'personalityTests.tests.big5.items', { returnObjects: true }) as string[]
  const scale = t(`personalityTests.scales.${test.scaleKey}` as 'personalityTests.scales.accuracy', { returnObjects: true }) as string[]
  const stem = test.hasStem ? t('personalityTests.tests.wip.stem') : undefined
  const total = test.count
  const totalPages = Math.ceil(total / PAGE_SIZE)
  const [page, setPage] = useState(0)
  const [answers, setAnswers] = useState<Record<number, number>>({})
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [activeQ, setActiveQ] = useState(0)
  const activeQRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    activeQRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [activeQ])

  const pageStart = page * PAGE_SIZE
  const pageEnd = Math.min(pageStart + PAGE_SIZE, total)
  const pageQs = items.slice(pageStart, pageEnd)

  const pageAnswered = pageQs.every((_, i) => answers[pageStart + i] !== undefined)
  const allAnswered = items.every((_, i) => answers[i] !== undefined)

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
      if (n >= 1 && n <= scale.length) { e.preventDefault(); answerActive(n) }
      else if (e.key === 'ArrowDown' || e.key === 'ArrowRight') { e.preventDefault(); setActiveQ((q) => Math.min(q + 1, pageQs.length - 1)) }
      else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') { e.preventDefault(); setActiveQ((q) => Math.max(q - 1, 0)) }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [answerActive, pageQs.length, scale.length])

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

      {stem && (
        <p className="text-sm font-medium text-foreground mb-2">{stem}</p>
      )}
      <p className="text-xs text-muted-foreground mb-3">
        {t('personalityTests.keyboardTip', { max: scale.length })}
      </p>

      <div className="space-y-4">
        {pageQs.map((text, idx) => {
          const gi = pageStart + idx
          const isActive = idx === activeQ
          return (
            <div
              key={gi}
              ref={isActive ? activeQRef : null}
              onClick={() => setActiveQ(idx)}
              className={`border rounded-md p-4 cursor-pointer transition-colors shadow-xs ${
                isActive ? 'border-primary bg-accent/30 ring-2 ring-primary/40' : 'border-hairline bg-card'
              }`}
            >
              <p className="text-sm text-foreground mb-3">
                <span className="text-muted-foreground text-xs mr-2">{gi + 1}.</span>
                {text}
              </p>
              {/* One-of-N Likert selection: expose as a radiogroup so AT
                  announces the single-selection constraint and current
                  value — independent buttons hide both. */}
              <div
                role="radiogroup"
                aria-label={text}
                className={
                  isMobile
                    ? 'flex flex-col gap-1.5'
                    : `grid gap-1 ${scale.length === 6 ? 'grid-cols-6' : 'grid-cols-5'}`
                }
              >
                {scale.map((label, vi) => (
                  <button
                    key={vi}
                    type="button"
                    role="radio"
                    aria-checked={answers[gi] === vi + 1}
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
      <p className="text-xs italic text-muted-foreground leading-snug">
        {t('personalityTests.reliabilityDisclaimer')}
      </p>
      {/* Scope, as distinct from reliability. The disclaimer above says the
          scores move; this one says what the instruments ARE NOT.
          Load-bearing rather than decorative: Wet BIG art. 25 reserves
          "psychologisch onderzoek ... met het oog op diens gezondheidstoestand"
          to registered gezondheidszorgpsychologen — the reservation turns on
          the HEALTH purpose, not on the technique. Stating a career purpose
          plainly is what keeps these instruments on the right side of it, and
          the Neuroticism narratives discuss anxiety and rumination, so the
          reader could otherwise reasonably infer otherwise. See docs/24 §5a. */}
      <p className="text-xs italic text-muted-foreground leading-snug">
        {t('personalityTests.scopeDisclaimer')}
      </p>
      {dims.map((dim) => {
        const score = scores[dim] ?? 0
        // High = ≥66, low = ≤33, mid otherwise. Each band has its own
        // narrative key explaining what the score MEANS in career terms.
        const band = bandOf(score)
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

/** The assessments surface, mountable on its own page or inside the Career
 * Base "How you work" tab (2026-09-06, plan Step 0c). `embedded` drops the
 * page container and header — the host supplies both — and nothing else
 * changes: loading, the quiz, results, reset and the O*NET notice are the
 * same tree either way. */
export function PersonalityTestsBody({ embedded = false }: { embedded?: boolean }) {
  const { t } = useTranslation()
  useSurfaceView('personality')
  const [activeTest, setActiveTest] = useState<TestDef | null>(null)
  const [results, setResults] = useState<PersonalityResult[]>([])
  const [loading, setLoading] = useState(true)
  const [resetting, setResetting] = useState<string | null>(null)
  const [resetTarget, setResetTarget] = useState<string | null>(null)
  const [justFinished, setJustFinished] = useState<string | null>(null)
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
    setJustFinished(result.test_kind)
  }

  // Land on the new result, not at the top of a list of four tests.
  useEffect(() => {
    if (!justFinished) return
    document.getElementById(`test-${justFinished}`)?.scrollIntoView({ block: 'start' })
    setJustFinished(null)
  }, [justFinished])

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
    const skeletons = (
      <>
        {!embedded && <Skeleton className="h-8 w-48" />}
        {!embedded && <Skeleton className="h-4 w-96" />}
        {[1, 2, 3, 4].map(i => <Skeleton key={i} className="h-32 w-full" />)}
      </>
    )
    if (embedded) return <div className="space-y-4">{skeletons}</div>
    return (
      <PageContainer size="md" className="space-y-4">
        {skeletons}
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

  const content = (
    <>
      <motion.div
        className="grid grid-cols-1 gap-4"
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
            <motion.div key={test.kind} id={`test-${test.kind}`} className="scroll-mt-20" variants={reduce ? undefined : STAGGER_ITEM}>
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
                    <p className="text-xs text-muted-foreground mt-1.5">
                      {t('personalityTests.testMeta', { count: test.count, minutes: test.minutesEach })}
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-2 shrink-0">
                    <Button
                      size="sm"
                      onClick={() => { setActiveTest(test); window.scrollTo(0, 0) }}
                    >
                      {result ? t('personalityTests.retake') : t('personalityTests.takeTest')}
                    </Button>
                    {test.deepVariant && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => { setActiveTest(test.deepVariant!); window.scrollTo(0, 0) }}
                        title={t('personalityTests.deepProfileHint')}
                      >
                        {t('personalityTests.deepProfile')}
                      </Button>
                    )}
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
                    {/* Deep-profile facet grid: present only when the last
                        sitting was the IPIP-NEO-120 (facet keys in scores).
                        Labels only, no narratives — the coach reads the
                        numbers via _strategy_context. */}
                    {test.kind === 'big5' && result.scores['O1'] !== undefined && (
                      <div className="mt-4">
                        <p className="text-xs uppercase tracking-wide text-muted-foreground mb-2">
                          {t('personalityTests.facetHeading')}
                        </p>
                        <div className="grid grid-cols-2 gap-x-6 gap-y-1.5">
                          {BIG5_FACETS.map((f) => (
                            <div key={f} className="flex items-center gap-2">
                              <span className="text-xs text-foreground flex-1 truncate">
                                {t(`personalityTests.tests.big5.facets.${f}` as 'personalityTests.tests.big5.facets.O1')}
                              </span>
                              <div className="h-1.5 w-16 bg-muted rounded overflow-hidden shrink-0">
                                <div className="h-1.5 bg-primary rounded" style={{ width: `${result.scores[f] ?? 0}%` }} />
                              </div>
                              <span className="text-xs text-muted-foreground tabular-nums w-8 text-right">
                                {result.scores[f] ?? 0}%
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                    <TestNextSteps testKind={test.kind} scores={result.scores} />
                    <p className="text-xs text-muted-foreground mt-3">
                      {t('personalityTests.lastTaken', { date: formatDate(result.taken_at, { dateStyle: 'medium' }) })}
                    </p>
                  </div>
                )}
              </CardContent>
            </Card>
            </motion.div>
          )
        })}
      </motion.div>

      <OtherTestResultsCard className="mt-8" />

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

      {/* O*NET attribution. Required by the O*NET Tools Developer License, which
          applies because we ADAPTED the instruments (four languages, our own
          scoring bands and narratives) rather than reproducing them verbatim —
          the verbatim route would be CC BY-ND instead.
          The licence wants the notice "in a conspicuous manner directly on the
          Adapted Material", so it belongs on this page and not only in a
          comment: it lived at PersonalityTests.tsx:240 as source documentation
          until 2026-08-26, which discharged nothing. Wording follows the
          licence's prescribed text — do not paraphrase it for tone.
          No registration, approval or fee is involved; the licence is worldwide
          and royalty-free. See docs/24. */}
      <p className="mt-10 border-t border-hairline pt-5 text-[11px] leading-relaxed text-muted-foreground">
        {t('personalityTests.onetNotice')}{' '}
        <Link to="/personality/attributions" className="underline hover:text-foreground">
          {t('personalityTests.onetModificationsLink')}
        </Link>
      </p>
    </>
  )

  if (embedded) return <div>{content}</div>
  return (
    <PageContainer size="md">
      <PageHeader
        title={t('personalityTests.title')}
        description={t('personalityTests.subtitle')}
        divider={false}
      />
      {content}
    </PageContainer>
  )
}

/** Standalone page form. Unrouted since 2026-09-06 (/personality redirects
 * to the Career Base tab) but kept so the surface still works on its own. */
export default function PersonalityTests() {
  return <PersonalityTestsBody />
}
