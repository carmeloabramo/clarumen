import type { JobStatus, OutcomeReason, PassDriver } from '../types'

/**
 * Outcome vocabulary — the frontend mirror of
 * backend/app/services/job_outcomes.py (plan Step 1, 2026-09-06). Pure so
 * it is unit-tested (the only kind of frontend test the repo collects).
 *
 * A role the candidate passed on after reading the assessment and a role
 * the employer rejected land in the same Closed column but are opposite
 * signals; the reason records the decider.
 */

export const OUTCOME_REASONS: readonly OutcomeReason[] = [
  'passed',
  'withdrew',
  'no_reply',
  'after_cv',
  'after_interview',
  'accepted',
  'declined',
] as const

export const PASS_DRIVERS: readonly PassDriver[] = [
  'fit',
  'compensation',
  'location',
  'energy',
  'timing',
  'other',
] as const

const TERMINAL: ReadonlySet<JobStatus> = new Set<JobStatus>(['rejected', 'offer'])

/** Reasons a status admits, in default chip order. */
const REASONS_FOR_STATUS: Partial<Record<JobStatus, readonly OutcomeReason[]>> = {
  rejected: ['passed', 'withdrew', 'no_reply', 'after_cv', 'after_interview'],
  offer: ['accepted', 'declined'],
}

/** The reason a transition most likely means, so the chip row leads with it. */
const DEFAULT_BY_TRANSITION: Record<string, OutcomeReason> = {
  'to_assess>rejected': 'passed',
  'applied>rejected': 'no_reply',
  'interview>rejected': 'after_interview',
  'offer>rejected': 'withdrew',
}

/** Candidate-decided reasons — the Closed view groups on this. */
export const CANDIDATE_DECIDED: ReadonlySet<OutcomeReason> = new Set<OutcomeReason>([
  'passed',
  'withdrew',
  'declined',
])

export function isTerminal(status: JobStatus): boolean {
  return TERMINAL.has(status)
}

export function defaultReason(prev: JobStatus | null | undefined, next: JobStatus): OutcomeReason | null {
  if (!isTerminal(next)) return null
  if (prev) {
    const hit = DEFAULT_BY_TRANSITION[`${prev}>${next}`]
    if (hit) return hit
  }
  return REASONS_FOR_STATUS[next]?.[0] ?? null
}

/** Reasons for a status with the transition's default first. */
export function reasonsForStatus(status: JobStatus, prev?: JobStatus | null): readonly OutcomeReason[] {
  const base = REASONS_FOR_STATUS[status] ?? []
  const lead = defaultReason(prev, status)
  if (!lead || !base.includes(lead)) return base
  return [lead, ...base.filter((r) => r !== lead)]
}

/** Which Closed-view group an outcome belongs to. `unrecorded` when null. */
export type OutcomeGroup = 'passed' | 'withdrew' | 'employer' | 'offer' | 'unrecorded'

export function outcomeGroup(status: JobStatus, reason: OutcomeReason | null): OutcomeGroup {
  if (status === 'offer') return reason ? 'offer' : 'unrecorded'
  if (!reason) return 'unrecorded'
  if (reason === 'passed') return 'passed'
  if (reason === 'withdrew') return 'withdrew'
  return 'employer'
}
