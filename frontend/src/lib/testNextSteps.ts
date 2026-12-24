import type { TestKind } from '../types'

export type Band = 'high' | 'mid' | 'low'

/** High = 66 and up, low = 33 and down. */
export function bandOf(score: number): Band {
  return score >= 66 ? 'high' : score <= 33 ? 'low' : 'mid'
}

export type Signal = { dim: string; band: 'high' | 'low' }

/** Which results get practical advice.
 *
 * Agreeableness and Emotional sensitivity are left out on purpose: the coach
 * is told never to raise them as topics (`_strategy_context`), and the page
 * follows the same rule. Interests and work values count only when high, since
 * a low score there is no reason to avoid a kind of work. */
const ADVISED: Record<TestKind, { dims: string[]; low: boolean }> = {
  big5: { dims: ['O', 'C', 'E'], low: true },
  riasec: { dims: ['R', 'I', 'A', 'S', 'E', 'C'], low: false },
  wip: { dims: ['ach', 'ind', 'rec', 'rel', 'sup', 'wc'], low: false },
  work_agency: { dims: ['se'], low: true },
}

/** The one or two results furthest from the middle; empty if none stands out. */
export function strongestSignals(kind: TestKind, scores: Record<string, number>): Signal[] {
  const { dims, low } = ADVISED[kind]
  return dims
    .filter((dim) => scores[dim] !== undefined)
    .map((dim) => ({ dim, band: bandOf(scores[dim]), distance: Math.abs(scores[dim] - 50) }))
    .filter((s): s is typeof s & { band: 'high' | 'low' } => s.band === 'high' || (low && s.band === 'low'))
    .sort((a, b) => b.distance - a.distance)
    .slice(0, 2)
    .map(({ dim, band }) => ({ dim, band }))
}
