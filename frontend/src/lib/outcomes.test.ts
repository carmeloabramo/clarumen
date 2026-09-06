import { describe, expect, it } from 'vitest'
import {
  CANDIDATE_DECIDED,
  OUTCOME_REASONS,
  PASS_DRIVERS,
  defaultReason,
  isTerminal,
  outcomeGroup,
  reasonsForStatus,
} from './outcomes'

describe('outcomes vocabulary', () => {
  it('lists seven reasons and six drivers, matching the backend', () => {
    expect(OUTCOME_REASONS).toHaveLength(7)
    expect(PASS_DRIVERS).toHaveLength(6)
  })

  it('only rejected and offer are terminal', () => {
    expect(isTerminal('rejected')).toBe(true)
    expect(isTerminal('offer')).toBe(true)
    expect(isTerminal('applied')).toBe(false)
    expect(isTerminal('to_assess')).toBe(false)
    expect(isTerminal('interview')).toBe(false)
  })

  it('leads with the reason the previous column implies', () => {
    expect(defaultReason('to_assess', 'rejected')).toBe('passed')
    expect(defaultReason('applied', 'rejected')).toBe('no_reply')
    expect(defaultReason('interview', 'rejected')).toBe('after_interview')
    expect(defaultReason('offer', 'rejected')).toBe('withdrew')
    expect(defaultReason('interview', 'offer')).toBe('accepted')
    expect(defaultReason(null, 'rejected')).toBe('passed')
    expect(defaultReason('applied', 'interview')).toBeNull()
  })

  it('orders chips with the default first and keeps the full set', () => {
    const r = reasonsForStatus('rejected', 'applied')
    expect(r[0]).toBe('no_reply')
    expect([...r].sort()).toEqual(['after_cv', 'after_interview', 'no_reply', 'passed', 'withdrew'])
    expect(reasonsForStatus('offer')).toEqual(['accepted', 'declined'])
    expect(reasonsForStatus('applied')).toEqual([])
  })

  it('never suggests a reason the status rejects', () => {
    for (const prev of ['to_assess', 'applied', 'interview', 'offer', 'rejected', null] as const) {
      for (const next of ['rejected', 'offer'] as const) {
        const d = defaultReason(prev, next)
        expect(reasonsForStatus(next)).toContain(d)
      }
    }
  })

  it('groups outcomes for the Closed view', () => {
    expect(outcomeGroup('rejected', 'passed')).toBe('passed')
    expect(outcomeGroup('rejected', 'withdrew')).toBe('withdrew')
    expect(outcomeGroup('rejected', 'no_reply')).toBe('employer')
    expect(outcomeGroup('rejected', 'after_interview')).toBe('employer')
    expect(outcomeGroup('offer', 'declined')).toBe('offer')
    expect(outcomeGroup('offer', null)).toBe('unrecorded')
    expect(outcomeGroup('rejected', null)).toBe('unrecorded')
  })

  it('declined is the candidate deciding, no_reply is not', () => {
    expect(CANDIDATE_DECIDED.has('declined')).toBe(true)
    expect(CANDIDATE_DECIDED.has('no_reply')).toBe(false)
  })
})
