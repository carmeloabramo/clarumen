import { describe, expect, it } from 'vitest'
import { ApiError } from '../api'
import type { CoachAction } from '../types'
import { actionErrorKind, isOverdue, localToday, splitActions } from './practice'

const NOW = new Date(2026, 10, 14, 23, 59) // 14 Nov 2026, local, late evening

describe('localToday / isOverdue', () => {
  it('uses the local calendar date', () => {
    expect(localToday(NOW)).toBe('2026-11-14')
    expect(localToday(new Date(2026, 0, 5, 0, 1))).toBe('2026-01-05')
  })
  it('is overdue only when strictly before today', () => {
    expect(isOverdue('2026-11-13', NOW)).toBe(true)
    expect(isOverdue('2026-11-14', NOW)).toBe(false)
    expect(isOverdue('2026-11-15', NOW)).toBe(false)
  })
  it('ignores null and malformed dates', () => {
    expect(isOverdue(null, NOW)).toBe(false)
    expect(isOverdue('', NOW)).toBe(false)
    expect(isOverdue('yesterday', NOW)).toBe(false)
  })
})

describe('actionErrorKind', () => {
  const err = (status: number, code?: string) => new ApiError(status, 'x', code ? { code } : undefined)
  it('maps each code', () => {
    expect(actionErrorKind(err(422, 'action_rejected'))).toBe('rejected')
    expect(actionErrorKind(err(422, 'empty_action'))).toBe('empty')
    expect(actionErrorKind(err(409, 'too_many_actions'))).toBe('too_many')
    expect(actionErrorKind(err(409, 'action_resolved'))).toBe('resolved')
    expect(actionErrorKind(err(429))).toBe('rate_limited')
    expect(actionErrorKind(err(404))).toBe('gone')
  })
  it('falls back to unknown', () => {
    expect(actionErrorKind(err(500))).toBe('unknown')
    expect(actionErrorKind(err(422))).toBe('unknown')
    expect(actionErrorKind(new Error('boom'))).toBe('unknown')
  })
})

describe('splitActions', () => {
  const a = (id: string, status: CoachAction['status'], created: string, resolved: string | null = null): CoachAction => ({
    id, text: id, due_date: null, status, client_note: null, created_at: created, resolved_at: resolved,
  })
  it('splits, orders and does not mutate', () => {
    const input = [
      a('o1', 'open', '2026-11-01T00:00:00Z'),
      a('d1', 'done', '2026-10-01T00:00:00Z', '2026-10-05T00:00:00Z'),
      a('o2', 'open', '2026-11-02T00:00:00Z'),
      a('x1', 'dropped', '2026-10-02T00:00:00Z', '2026-10-09T00:00:00Z'),
    ]
    const copy = [...input]
    const { open, answered } = splitActions(input)
    expect(open.map((x) => x.id)).toEqual(['o2', 'o1'])
    expect(answered.map((x) => x.id)).toEqual(['x1', 'd1'])
    expect(input).toEqual(copy)
  })
})
