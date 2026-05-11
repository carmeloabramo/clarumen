import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { PersonalityResult, TestKind } from '../types'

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

const BIG5_LABELS: Record<string, string> = {
  O: "Openness",
  C: "Conscientiousness",
  E: "Extraversion",
  A: "Agreeableness",
  N: "Neuroticism",
}

const RIASEC_LABELS: Record<string, string> = {
  R: "Realistic",
  I: "Investigative",
  A: "Artistic",
  S: "Social",
  E: "Enterprising",
  C: "Conventional",
}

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
  name: string
  description: string
  questions: [string, string, boolean][] | [string, string][]
  scale: string[]
  labels: Record<string, string>
  dims: string[]
  score: (answers: Record<number, number>) => Record<string, number>
  minutesEach: number
}

const TESTS: TestDef[] = [
  {
    kind: "big5",
    name: "Big Five (OCEAN)",
    description:
      "Measures five core personality dimensions: Openness, Conscientiousness, Extraversion, Agreeableness, and Neuroticism. Based on the IPIP (International Personality Item Pool) — public domain, scientifically validated.",
    questions: BIG5_QUESTIONS,
    scale: BIG5_SCALE,
    labels: BIG5_LABELS,
    dims: ["O", "C", "E", "A", "N"],
    score: scoreBig5,
    minutesEach: 8,
  },
  {
    kind: "riasec",
    name: "Holland Codes (RIASEC)",
    description:
      "Identifies your career interest type across six categories: Realistic, Investigative, Artistic, Social, Enterprising, and Conventional. Maps directly to job families and role suggestions.",
    questions: RIASEC_QUESTIONS,
    scale: RIASEC_SCALE,
    labels: RIASEC_LABELS,
    dims: ["R", "I", "A", "S", "E", "C"],
    score: scoreRiasec,
    minutesEach: 5,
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
      if (n >= 1 && n <= 5) { e.preventDefault(); answerActive(n) }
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
      setError(e instanceof Error ? e.message : 'Failed to save results')
    } finally {
      setSubmitting(false)
    }
  }

  const answeredCount = Object.keys(answers).length

  return (
    <div className="p-6 max-w-2xl mx-auto">
      <button onClick={onBack} className="text-sm text-neutral-500 hover:text-neutral-900 mb-6 block">
        ← Back
      </button>

      <div className="mb-6">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-lg font-semibold">{test.name}</h2>
          <span className="text-sm text-neutral-500">{answeredCount} / {total} answered</span>
        </div>
        <div className="h-1.5 bg-neutral-200 rounded overflow-hidden">
          <div
            className="h-1.5 bg-brand-600 rounded transition-all duration-300"
            style={{ width: `${(answeredCount / total) * 100}%` }}
          />
        </div>
        <p className="text-xs text-neutral-400 mt-2">
          Page {page + 1} of {totalPages} — rate how accurately each statement describes you
        </p>
      </div>

      <p className="text-xs text-neutral-400 mb-3">Tip: press 1–5 to answer, arrow keys to move between questions</p>

      <div className="space-y-4">
        {pageQs.map((q, idx) => {
          const gi = pageStart + idx
          const text = q[0]
          const isActive = idx === activeQ
          return (
            <div
              key={gi}
              onClick={() => setActiveQ(idx)}
              className={`border rounded p-4 cursor-pointer transition-colors ${
                isActive ? 'border-neutral-400 bg-neutral-50' : 'border-neutral-200'
              }`}
            >
              <p className="text-sm text-neutral-800 mb-3">
                <span className="text-neutral-400 text-xs mr-2">{gi + 1}.</span>
                {text}
              </p>
              <div className="grid grid-cols-5 gap-1">
                {test.scale.map((label, vi) => (
                  <button
                    key={vi}
                    onClick={(e) => { e.stopPropagation(); setActiveQ(idx); setAnswers((prev) => ({ ...prev, [gi]: vi + 1 })); setActiveQ((q) => Math.min(q + 1, pageQs.length - 1)) }}
                    className={`px-1 py-2 text-xs rounded border text-center leading-tight transition-colors ${
                      answers[gi] === vi + 1
                        ? 'bg-brand-700 text-white border-brand-700'
                        : 'border-neutral-200 text-neutral-600 hover:border-neutral-400'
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
        <button
          onClick={() => goTo(page - 1)}
          disabled={page === 0}
          className="px-4 py-2 text-sm border border-neutral-300 rounded disabled:opacity-30 hover:border-neutral-500"
        >
          Previous
        </button>

        {page < totalPages - 1 ? (
          <button
            onClick={() => goTo(page + 1)}
            disabled={!pageAnswered}
            className="px-4 py-2 text-sm bg-brand-700 text-white rounded disabled:opacity-40 hover:bg-brand-800 transition-colors"
          >
            Next
          </button>
        ) : (
          <button
            onClick={handleSubmit}
            disabled={!allAnswered || submitting}
            className="px-4 py-2 text-sm bg-brand-700 text-white rounded disabled:opacity-40 hover:bg-brand-800 transition-colors"
          >
            {submitting ? 'Saving…' : 'Submit'}
          </button>
        )}
      </div>

      {error && <p className="text-sm text-red-600 mt-3">{error}</p>}
    </div>
  )
}

function ResultBars({
  scores,
  labels,
  dims,
}: {
  scores: Record<string, number>
  labels: Record<string, string>
  dims: string[]
}) {
  return (
    <div className="space-y-2.5">
      {dims.map((dim) => (
        <div key={dim}>
          <div className="flex justify-between text-sm mb-1">
            <span className="text-neutral-700">{labels[dim]}</span>
            <span className="text-neutral-500 tabular-nums">{scores[dim] ?? 0}%</span>
          </div>
          <div className="h-2 bg-neutral-100 rounded overflow-hidden">
            <div
              className="h-2 bg-neutral-800 rounded transition-all duration-500"
              style={{ width: `${scores[dim] ?? 0}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}

export default function PersonalityTests() {
  const [activeTest, setActiveTest] = useState<TestDef | null>(null)
  const [results, setResults] = useState<PersonalityResult[]>([])
  const [loading, setLoading] = useState(true)
  const [resetting, setResetting] = useState<string | null>(null)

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

  const handleReset = async (kind: string) => {
    if (!confirm('Reset this test result? This cannot be undone.')) return
    setResetting(kind)
    try {
      await api.delete(`/personality/results/${kind}`)
      setResults((prev) => prev.filter((r) => r.test_kind !== kind))
    } finally {
      setResetting(null)
    }
  }

  if (loading) return <div className="p-6 text-sm text-neutral-500">Loading…</div>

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
    <div className="p-6 max-w-3xl mx-auto">
      <h1 className="text-2xl font-semibold mb-1">Personality tests</h1>
      <p className="text-sm text-neutral-500 mb-8">
        Results are saved to your profile and automatically included in career coaching and strategy generation.
      </p>

      <div className="grid gap-4">
        {TESTS.map((test) => {
          const result = results.find((r) => r.test_kind === test.kind)
          return (
            <div key={test.kind} className="border border-neutral-200 rounded p-5">
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-medium text-neutral-900">{test.name}</span>
                    {result && (
                      <span className="text-xs bg-neutral-100 text-neutral-600 px-2 py-0.5 rounded">
                        Completed
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-neutral-500">{test.description}</p>
                  <p className="text-xs text-neutral-400 mt-1.5">
                    {test.questions.length} questions · ~{test.minutesEach} min
                  </p>
                </div>
                <div className="flex flex-col items-end gap-2 shrink-0">
                  <button
                    onClick={() => { setActiveTest(test); window.scrollTo(0, 0) }}
                    className="px-3 py-1.5 text-sm bg-brand-700 text-white rounded hover:bg-brand-800 transition-colors"
                  >
                    {result ? 'Retake' : 'Take test'}
                  </button>
                  {result && (
                    <button
                      onClick={() => handleReset(test.kind)}
                      disabled={resetting === test.kind}
                      className="text-xs text-neutral-400 hover:text-red-500 disabled:opacity-50"
                    >
                      {resetting === test.kind ? 'Resetting…' : 'Reset'}
                    </button>
                  )}
                </div>
              </div>

              {result && (
                <div className="mt-5 pt-4 border-t border-neutral-100">
                  <ResultBars scores={result.scores} labels={test.labels} dims={test.dims} />
                  <p className="text-xs text-neutral-400 mt-3">
                    Last taken {new Date(result.taken_at).toLocaleDateString(undefined, { dateStyle: 'medium' })}
                  </p>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
