import { describe, expect, it } from 'vitest'
import { ApiError } from '../api'
import type { ClientLink, CoachLink } from '../types'
import {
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
