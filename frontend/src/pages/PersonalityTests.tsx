import { useCallback, useEffect, useRef, useState } from 'react'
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
import { useSurfaceView } from '../hooks/useSurfaceView'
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

// IPIP-NEO-120 (Johnson, 2014) — deep trait profile, public domain.
// Items + facet keys + reverse-keying taken verbatim from the official
// IPIP-NEO-ItemKey.xls in Johnson's OSF scoring-key repository
// (https://osf.io/ycvdk/, file osf.io/download/yk3fd/), the 120-item
// Short# subset of the IPIP-NEO-300. Citation: Johnson, J. A. (2014).
// Measuring thirty facets of the Five Factor Model with a 120-item
// public domain inventory. J. of Research in Personality, 51, 78-89.
// 30 facets x 4 items; facet key O1..N6; domain = mean of its 6 facets.
// [text, facet key, reverse-keyed]
const BIG5_DEEP_QUESTIONS: [string, string, boolean][] = [
  ["Worry about things.", "N1", false],
  ["Make friends easily.", "E1", false],
  ["Have a vivid imagination.", "O1", false],
  ["Trust others.", "A1", false],
  ["Complete tasks successfully.", "C1", false],
  ["Get angry easily.", "N2", false],
  ["Love large parties.", "E2", false],
  ["Believe in the importance of art.", "O2", false],
  ["Use others for my own ends.", "A2", true],
  ["Like to tidy up.", "C2", false],
  ["Often feel blue.", "N3", false],
  ["Take charge.", "E3", false],
  ["Experience my emotions intensely.", "O3", false],
  ["Love to help others.", "A3", false],
  ["Keep my promises.", "C3", false],
  ["Find it difficult to approach others.", "N4", false],
  ["Am always busy.", "E4", false],
  ["Prefer variety to routine.", "O4", false],
  ["Love a good fight.", "A4", true],
  ["Work hard.", "C4", false],
  ["Go on binges.", "N5", false],
  ["Love excitement.", "E5", false],
  ["Love to read challenging material.", "O5", false],
  ["Believe that I am better than others.", "A5", true],
  ["Am always prepared.", "C5", false],
  ["Panic easily.", "N6", false],
  ["Radiate joy.", "E6", false],
  ["Tend to vote for liberal political candidates.", "O6", false],
  ["Sympathize with the homeless.", "A6", false],
  ["Jump into things without thinking.", "C6", true],
  ["Fear for the worst.", "N1", false],
  ["Feel comfortable around people.", "E1", false],
  ["Enjoy wild flights of fantasy.", "O1", false],
  ["Believe that others have good intentions.", "A1", false],
  ["Excel in what I do.", "C1", false],
  ["Get irritated easily.", "N2", false],
  ["Talk to a lot of different people at parties.", "E2", false],
  ["See beauty in things that others might not notice.", "O2", false],
  ["Cheat to get ahead.", "A2", true],
  ["Often forget to put things back in their proper place.", "C2", true],
  ["Dislike myself.", "N3", false],
  ["Try to lead others.", "E3", false],
  ["Feel others' emotions.", "O3", false],
  ["Am concerned about others.", "A3", false],
  ["Tell the truth.", "C3", false],
  ["Am afraid to draw attention to myself.", "N4", false],
  ["Am always on the go.", "E4", false],
  ["Prefer to stick with things that I know.", "O4", true],
  ["Yell at people.", "A4", true],
  ["Do more than what's expected of me.", "C4", false],
  ["Rarely overindulge.", "N5", true],
  ["Seek adventure.", "E5", false],
  ["Avoid philosophical discussions.", "O5", true],
  ["Think highly of myself.", "A5", true],
  ["Carry out my plans.", "C5", false],
  ["Become overwhelmed by events.", "N6", false],
  ["Have a lot of fun.", "E6", false],
  ["Believe that there is no absolute right or wrong.", "O6", false],
  ["Feel sympathy for those who are worse off than myself.", "A6", false],
  ["Make rash decisions.", "C6", true],
  ["Am afraid of many things.", "N1", false],
  ["Avoid contacts with others.", "E1", true],
  ["Love to daydream.", "O1", false],
  ["Trust what people say.", "A1", false],
  ["Handle tasks smoothly.", "C1", false],
  ["Lose my temper.", "N2", false],
  ["Prefer to be alone.", "E2", true],
  ["Do not like poetry.", "O2", true],
  ["Take advantage of others.", "A2", true],
  ["Leave a mess in my room.", "C2", true],
  ["Am often down in the dumps.", "N3", false],
  ["Take control of things.", "E3", false],
  ["Rarely notice my emotional reactions.", "O3", true],
  ["Am indifferent to the feelings of others.", "A3", true],
  ["Break rules.", "C3", true],
  ["Only feel comfortable with friends.", "N4", false],
  ["Do a lot in my spare time.", "E4", false],
  ["Dislike changes.", "O4", true],
  ["Insult people.", "A4", true],
  ["Do just enough work to get by.", "C4", true],
  ["Easily resist temptations.", "N5", true],
  ["Enjoy being reckless.", "E5", false],
  ["Have difficulty understanding abstract ideas.", "O5", true],
  ["Have a high opinion of myself.", "A5", true],
  ["Waste my time.", "C5", true],
  ["Feel that I'm unable to deal with things.", "N6", false],
  ["Love life.", "E6", false],
  ["Tend to vote for conservative political candidates.", "O6", true],
  ["Am not interested in other people's problems.", "A6", true],
  ["Rush into things.", "C6", true],
  ["Get stressed out easily.", "N1", false],
  ["Keep others at a distance.", "E1", true],
  ["Like to get lost in thought.", "O1", false],
  ["Distrust people.", "A1", true],
  ["Know how to get things done.", "C1", false],
  ["Am not easily annoyed.", "N2", true],
  ["Avoid crowds.", "E2", true],
  ["Do not enjoy going to art museums.", "O2", true],
  ["Obstruct others' plans.", "A2", true],
  ["Leave my belongings around.", "C2", true],
  ["Feel comfortable with myself.", "N3", true],
  ["Wait for others to lead the way.", "E3", true],
  ["Don't understand people who get emotional.", "O3", true],
  ["Take no time for others.", "A3", true],
  ["Break my promises.", "C3", true],
  ["Am not bothered by difficult social situations.", "N4", true],
  ["Like to take it easy.", "E4", true],
  ["Am attached to conventional ways.", "O4", true],
  ["Get back at others.", "A4", true],
  ["Put little time and effort into my work.", "C4", true],
  ["Am able to control my cravings.", "N5", true],
  ["Act wild and crazy.", "E5", false],
  ["Am not interested in theoretical discussions.", "O5", true],
  ["Boast about my virtues.", "A5", true],
  ["Have difficulty starting tasks.", "C5", true],
  ["Remain calm under pressure.", "N6", true],
  ["Look at the bright side of life.", "E6", false],
  ["Believe that we should be tough on crime.", "O6", true],
  ["Try not to think about the needy.", "A6", true],
  ["Act without thinking.", "C6", true],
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
// [text, dimension (R/I/A/S/E/C)]
const RIASEC_QUESTIONS: [string, string][] = [
  // Realistic
  ["Build kitchen cabinets", "R"],
  ["Repair household appliances", "R"],
  ["Assemble electronic parts", "R"],
  ["Drive a truck to deliver packages to offices and homes", "R"],
  ["Test the quality of parts before shipment", "R"],
  // Investigative
  ["Develop a new medicine", "I"],
  ["Study ways to reduce water pollution", "I"],
  ["Conduct chemical experiments", "I"],
  ["Examine blood samples using a microscope", "I"],
  ["Develop a way to better predict the weather", "I"],
  // Artistic
  ["Write books or plays", "A"],
  ["Compose or arrange music", "A"],
  ["Create special effects for movies", "A"],
  ["Paint sets for plays", "A"],
  ["Write scripts for movies or television shows", "A"],
  // Social
  ["Help people with personal or emotional problems", "S"],
  ["Give career guidance to people", "S"],
  ["Perform rehabilitation therapy", "S"],
  ["Do volunteer work at a non-profit organization", "S"],
  ["Teach a high-school class", "S"],
  // Enterprising
  ["Manage a department within a large company", "E"],
  ["Start your own business", "E"],
  ["Negotiate business contracts", "E"],
  ["Market a new line of clothing", "E"],
  ["Sell merchandise at a department store", "E"],
  // Conventional
  ["Load computer software into a large computer network", "C"],
  ["Operate a calculator", "C"],
  ["Keep shipping and receiving records", "C"],
  ["Inventory supplies using a hand-held computer", "C"],
  ["Stamp, sort and distribute mail for an organization", "C"],
]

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
// [statement completion, value key]
const WIP_STEM = "On my ideal job it is important that…"
const WIP_QUESTIONS: [string, string][] = [
  ["…I make use of my abilities.", "ach"],
  ["…I would be treated fairly by the company.", "sup"],
  ["…I could be busy all the time.", "wc"],
  ["…the job would provide an opportunity for advancement.", "rec"],
  ["…I could give directions and instructions to others.", "rec"],
  ["…the work could give me a feeling of accomplishment.", "ach"],
  ["…my pay would compare well with that of other workers.", "wc"],
  ["…my co-workers would be easy to get along with.", "rel"],
  ["…I could try out my own ideas.", "ind"],
  ["…I could work alone.", "wc"],
  ["…I would never be pressured to do things that go against my sense of right and wrong.", "rel"],
  ["…I could receive recognition for the work I do.", "rec"],
  ["…I could make decisions on my own.", "ind"],
  ["…the job would provide for steady employment.", "wc"],
  ["…I could do things for other people.", "rel"],
  ["…I have supervisors who would back up their workers with management.", "sup"],
  ["…I have supervisors who train their workers well.", "sup"],
  ["…I could do something different every day.", "wc"],
  ["…the job would have good working conditions.", "wc"],
  ["…I could plan my work with little supervision.", "ind"],
]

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
// [text, reverse-keyed]
const AGENCY_QUESTIONS: [string, string, boolean][] = [
  ["Complete tasks successfully.", "se", false],
  ["Excel in what I do.", "se", false],
  ["Handle tasks smoothly.", "se", false],
  ["Am sure of my ground.", "se", false],
  ["Come up with good solutions.", "se", false],
  ["Know how to get things done.", "se", false],
  ["Misjudge situations.", "se", true],
  ["Don't understand things.", "se", true],
  ["Have little to contribute.", "se", true],
  ["Don't see the consequences of things.", "se", true],
]

const BIG5_SCALE = ["Very Inaccurate", "Moderately Inaccurate", "Neutral", "Moderately Accurate", "Very Accurate"]
// Official Interest Profiler response scale (like/dislike), per the
// O*NET IP family — replaces the previous frequency-style scale.
const RIASEC_SCALE = ["Strongly dislike", "Dislike", "Unsure", "Like", "Strongly like"]
const WIP_SCALE = ["Not important", "Slightly important", "Moderately important", "Very important", "Extremely important"]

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

function scoreBig5Deep(answers: Record<number, number>): Record<string, number> {
  // Per-facet: 4 items × 1–5, range 4–20 → 0–100. Domain = mean of its
  // six facets. Returns 35 flat keys ({O,C,E,A,N} + O1..N6) — flat so
  // the ScoresIn dict[str, float] contract and every existing OCEAN
  // consumer keep working; facet-key presence marks a deep result.
  const scores: Record<string, number> = {}
  for (const facet of BIG5_FACETS) {
    const items = BIG5_DEEP_QUESTIONS.map((q, i) => ({ q, i })).filter(({ q }) => q[1] === facet)
    const sum = items.reduce((acc, { q, i }) => {
      const raw = answers[i] ?? 3
      return acc + (q[2] ? 6 - raw : raw)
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
    const items = RIASEC_QUESTIONS.map((q, i) => ({ q, i })).filter(({ q }) => q[1] === dim)
    const sum = items.reduce((acc, { i }) => acc + (answers[i] ?? 3), 0)
    // Mini-IP: 5 items × 1–5, range 5–25 → normalize to 0–100
    scores[dim] = Math.round(((sum - 5) / 20) * 100)
  }
  return scores
}

function scoreWip(answers: Record<number, number>): Record<string, number> {
  const dims = ["ach", "ind", "rec", "rel", "sup", "wc"]
  const scores: Record<string, number> = {}
  for (const dim of dims) {
    const items = WIP_QUESTIONS.map((q, i) => ({ q, i })).filter(({ q }) => q[1] === dim)
    const avg = items.reduce((acc, { i }) => acc + (answers[i] ?? 3), 0) / items.length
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
  for (let i = 0; i < AGENCY_QUESTIONS.length; i++) {
    const raw = answers[i] ?? 3
    sum += AGENCY_QUESTIONS[i][2] ? 6 - raw : raw
  }
  // 10 items × 1–5, range 10–50 → 0–100; higher = stronger work
  // self-efficacy (positive framing by construction).
  return { se: Math.round(((sum - 10) / 40) * 100) }
}

type TestDef = {
  kind: TestKind
  questions: [string, string, boolean][] | [string, string][]
  scale: string[]
  dims: string[]
  score: (answers: Record<number, number>) => Record<string, number>
  minutesEach: number
  /** Instruction stem shown above the items (WIP statements complete it). */
  stem?: string
  /** Optional long-form variant of the same kind (IPIP-NEO-120 deep
   * profile on big5) — surfaced as a secondary action on the card.
   * Omit closes the type against variant chains (a deep variant cannot
   * itself carry a deep variant). */
  deepVariant?: Omit<TestDef, 'deepVariant'>
}

// IPIP-NEO-120 deep profile — same `big5` kind, latest sitting wins.
const BIG5_DEEP_DEF: Omit<TestDef, 'deepVariant'> = {
  kind: "big5",
  questions: BIG5_DEEP_QUESTIONS,
  scale: BIG5_SCALE,
  dims: ["O", "C", "E", "A", "N"],
  score: scoreBig5Deep,
  minutesEach: 15,
}

const TESTS: TestDef[] = [
  {
    kind: "big5",
    questions: BIG5_QUESTIONS,
    scale: BIG5_SCALE,
    dims: ["O", "C", "E", "A", "N"],
    score: scoreBig5,
    minutesEach: 8,
    deepVariant: BIG5_DEEP_DEF,
  },
  {
    kind: "riasec",
    questions: RIASEC_QUESTIONS,
    scale: RIASEC_SCALE,
    dims: ["R", "I", "A", "S", "E", "C"],
    score: scoreRiasec,
    minutesEach: 4,
  },
  {
    kind: "wip",
    questions: WIP_QUESTIONS,
    scale: WIP_SCALE,
    dims: ["ach", "ind", "rec", "rel", "sup", "wc"],
    score: scoreWip,
    minutesEach: 3,
    stem: WIP_STEM,
  },
  {
    kind: "work_agency",
    questions: AGENCY_QUESTIONS,
    scale: BIG5_SCALE,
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
  const total = test.questions.length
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
  }, [answerActive, pageQs.length, test.scale.length])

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

      {test.stem && (
        <p className="text-sm font-medium text-foreground mb-2">{test.stem}</p>
      )}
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
                    : `grid gap-1 ${test.scale.length === 6 ? 'grid-cols-6' : 'grid-cols-5'}`
                }
              >
                {test.scale.map((label, vi) => (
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
  useSurfaceView('personality')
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
