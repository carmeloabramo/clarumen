import { describe, expect, it } from 'vitest'
import { ApiError } from '../api'
import { demoExitPath, demoLandingPath, isDemoAccountError, isReauthRequired } from './demo'

describe('demoLandingPath', () => {
  it('sends the coach to the practice workspace', () => {
    expect(demoLandingPath('coach')).toBe('/practice')
  })
  it('sends everyone else to home', () => {
    expect(demoLandingPath('maya')).toBe('/home')
    expect(demoLandingPath('')).toBe('/home')
  })
})

describe('demoExitPath', () => {
  it('returns to admin demo when restored', () => {
    expect(demoExitPath(true)).toBe('/admin/demo')
  })
  it('goes to login when the admin session ended', () => {
    expect(demoExitPath(false)).toBe('/login')
  })
})

describe('error predicates', () => {
  it('detects reauth_required', () => {
    expect(isReauthRequired(new ApiError(403, 'reauth_required'))).toBe(true)
    expect(isReauthRequired(new ApiError(403, 'nope'))).toBe(false)
    expect(isReauthRequired(new ApiError(401, 'reauth_required'))).toBe(false)
    expect(isReauthRequired(new Error('reauth_required'))).toBe(false)
  })
  it('detects demo_account', () => {
    expect(isDemoAccountError(new ApiError(403, 'HTTP 403', { code: 'demo_account' }))).toBe(true)
    expect(isDemoAccountError(new ApiError(403, 'HTTP 403', { code: 'other' }))).toBe(false)
    expect(isDemoAccountError(new ApiError(403, 'HTTP 403'))).toBe(false)
    expect(isDemoAccountError(new ApiError(404, 'x', { code: 'demo_account' }))).toBe(false)
  })
})
