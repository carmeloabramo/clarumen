import { describe, expect, it } from 'vitest'
import { ApiError } from '../api'
import type { ClientLink, CoachLink, SharedAchievement, SharedJob, SharedRole } from '../types'
import {
  firstName,
  groupAchievementsByRole,
  hasDocuments,
  isNotShared,
  moreCount,
  normalizeStage,
  sortSharedJobs,
  inviteErrorKind,
  looksLikeEmail,
  pendingInvites,
  sharedScopes,
  sharesNothing,
  sortClients,
} from './practice'

const flags = (p: boolean, s: boolean, j: boolean) => ({
  share_profile: p,
  share_strategy: s,
  share_search: j,
})

const client = (id: string, status: ClientLink['status'], invited_at: string): ClientLink => ({
  id,
  client_email: `${id}@x.io`,
  client_name: null,
  status,
  ...flags(false, false, false),
  invited_at,
  responded_at: null,
  last_viewed_at: null,
})

describe('sharedScopes', () => {
  it('returns scopes in display order', () => {
    expect(sharedScopes(flags(true, false, true))).toEqual(['share_profile', 'share_search'])
  })
  it('detects sharing nothing', () => {
    expect(sharesNothing(flags(false, false, false))).toBe(true)
    expect(sharesNothing(flags(false, true, false))).toBe(false)
  })
})

describe('pendingInvites', () => {
  it('keeps only invited links', () => {
    const mk = (id: string, status: CoachLink['status']): CoachLink => ({
      id, coach_name: 'C', coach_email: 'c@x.io', status, note: null,
      ...flags(false, false, false), invited_at: '2026-01-01', responded_at: null,
    })
    expect(pendingInvites([mk('a', 'active'), mk('b', 'invited')]).map((l) => l.id)).toEqual(['b'])
  })
})

describe('sortClients', () => {
  it('orders by status then newest first, without mutating', () => {
    const input = [
      client('r', 'revoked', '2026-03-01'),
      client('i1', 'invited', '2026-01-01'),
      client('a', 'active', '2026-01-05'),
      client('i2', 'invited', '2026-02-01'),
    ]
    const out = sortClients(input)
    expect(out.map((c) => c.id)).toEqual(['a', 'i2', 'i1', 'r'])
    expect(input[0].id).toBe('r')
  })
})

describe('inviteErrorKind', () => {
  it('maps 409 codes', () => {
    expect(inviteErrorKind(new ApiError(409, 'x', { code: 'already_linked' }))).toBe('already_linked')
    expect(inviteErrorKind(new ApiError(409, 'x', { code: 'declined' }))).toBe('declined')
    expect(inviteErrorKind(new ApiError(409, 'x', { code: 'self_invite' }))).toBe('self_invite')
  })
  it('maps 422, 429 and unknowns', () => {
    expect(inviteErrorKind(new ApiError(422, 'x'))).toBe('invalid_email')
    expect(inviteErrorKind(new ApiError(429, 'x'))).toBe('rate_limited')
    expect(inviteErrorKind(new ApiError(409, 'x', { code: 'other' }))).toBe('unknown')
    expect(inviteErrorKind(new Error('boom'))).toBe('unknown')
  })
})

describe('looksLikeEmail', () => {
  it('accepts and rejects', () => {
    expect(looksLikeEmail(' a@b.co ')).toBe(true)
    expect(looksLikeEmail('nope')).toBe(false)
    expect(looksLikeEmail('a@b')).toBe(false)
  })
})

describe('normalizeStage', () => {
  it('passes known stages through', () => {
    for (const s of ['unknown', 'starting', 'profile', 'strategy', 'search'] as const) {
      expect(normalizeStage(s)).toBe(s)
    }
  })
  it('degrades anything else to unknown', () => {
    expect(normalizeStage('interviewing')).toBe('unknown')
    expect(normalizeStage('')).toBe('unknown')
    expect(normalizeStage(null)).toBe('unknown')
  })
})

describe('isNotShared', () => {
  it('is true only for a 404 ApiError', () => {
    expect(isNotShared(new ApiError(404, 'nope'))).toBe(true)
    expect(isNotShared(new ApiError(500, 'boom'))).toBe(false)
    expect(isNotShared(new Error('x'))).toBe(false)
  })
})

describe('moreCount', () => {
  it('is the hidden remainder, never negative', () => {
    expect(moreCount(3, 7)).toBe(4)
    expect(moreCount(3, 3)).toBe(0)
    expect(moreCount(5, 2)).toBe(0)
  })
})

describe('firstName', () => {
  it('takes the first word', () => {
    expect(firstName('  Anna Maria Rossi ')).toBe('Anna')
  })
  it('is null without a usable name', () => {
    expect(firstName(null)).toBeNull()
    expect(firstName('   ')).toBeNull()
  })
})

const job = (id: string, status: SharedJob['status'], updated_at: string, docs = false): SharedJob => ({
  id,
  title: id,
  company: 'Acme',
  location: null,
  status,
  fit_score: null,
  applied_at: null,
  outcome_reason: null,
  pass_driver: null,
  outcome_recorded_at: null,
  has_tailored_cv: docs,
  has_cover_letter: false,
  created_at: updated_at,
  updated_at,
})

describe('sortSharedJobs', () => {
  it('puts active statuses first and closed last, newest first within a status', () => {
    const jobs = [
      job('closed', 'rejected', '2026-05-01'),
      job('assess', 'to_assess', '2026-05-01'),
      job('applied-old', 'applied', '2026-01-01'),
      job('applied-new', 'applied', '2026-03-01'),
      job('offer', 'offer', '2026-02-01'),
      job('interview', 'interview', '2026-01-01'),
    ]
    expect(sortSharedJobs(jobs).map((j) => j.id)).toEqual([
      'interview',
      'offer',
      'applied-new',
      'applied-old',
      'assess',
      'closed',
    ])
  })
  it('does not mutate its input', () => {
    const jobs = [job('b', 'rejected', '2026-01-01'), job('a', 'interview', '2026-01-01')]
    sortSharedJobs(jobs)
    expect(jobs.map((j) => j.id)).toEqual(['b', 'a'])
  })
})

describe('hasDocuments', () => {
  it('is true when either document exists', () => {
    expect(hasDocuments(job('a', 'applied', '2026-01-01', true))).toBe(true)
    expect(hasDocuments({ has_tailored_cv: false, has_cover_letter: true })).toBe(true)
    expect(hasDocuments(job('a', 'applied', '2026-01-01'))).toBe(false)
  })
})

describe('groupAchievementsByRole', () => {
  const role = (id: string, start_date: string): SharedRole => ({
    id,
    company: 'Acme',
    title: id,
    start_date,
    end_date: null,
    location: null,
    summary: null,
    summary_bullets: [],
  })
  const ach = (id: string, role_id: string | null): SharedAchievement => ({
    id,
    role_id,
    title: id,
    context: null,
    metric: null,
    skills: [],
  })

  it('groups under the matching role, newest role first', () => {
    const { groups, unassigned } = groupAchievementsByRole(
      [role('old', '2018-01-01'), role('new', '2022-06-01')],
      [ach('a1', 'old'), ach('a2', 'new'), ach('a3', 'new')],
    )
    expect(groups.map((g) => g.role.id)).toEqual(['new', 'old'])
    expect(groups[0].achievements.map((a) => a.id)).toEqual(['a2', 'a3'])
    expect(groups[1].achievements.map((a) => a.id)).toEqual(['a1'])
    expect(unassigned).toEqual([])
  })
  it('keeps roleless and orphaned achievements, and roles with none', () => {
    const { groups, unassigned } = groupAchievementsByRole(
      [role('r', '2020-01-01')],
      [ach('free', null), ach('orphan', 'gone')],
    )
    expect(groups[0].achievements).toEqual([])
    expect(unassigned.map((a) => a.id)).toEqual(['free', 'orphan'])
  })
})
