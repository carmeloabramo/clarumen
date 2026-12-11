import { beforeEach, describe, expect, it } from 'vitest'
import { isConsentPath, saveOAuthReturn, takeOAuthReturn } from './oauthReturn'

// The unit tests run in node, which has no localStorage: a small in-memory one.
const store = new Map<string, string>()
Object.defineProperty(globalThis, 'localStorage', {
  configurable: true,
  value: {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  },
})

describe('oauthReturn', () => {
  beforeEach(() => localStorage.clear())

  it('round-trips a consent path once', () => {
    saveOAuthReturn('/oauth/authorize?client_id=clmc_x&state=1', 1000)
    expect(takeOAuthReturn(2000)).toBe('/oauth/authorize?client_id=clmc_x&state=1')
    expect(takeOAuthReturn(2000)).toBeNull()
  })

  it('expires after 30 minutes', () => {
    saveOAuthReturn('/oauth/authorize?a=1', 0)
    expect(takeOAuthReturn(31 * 60 * 1000)).toBeNull()
  })

  it('refuses anything but the consent page', () => {
    expect(isConsentPath('/home')).toBe(false)
    expect(isConsentPath('//evil.example/oauth/authorize?')).toBe(false)
    expect(isConsentPath('/oauth/authorize?x=//evil')).toBe(false)
    saveOAuthReturn('https://evil.example/', 0)
    expect(takeOAuthReturn(1)).toBeNull()
    localStorage.setItem('clarumen.oauthReturn', JSON.stringify({ path: '/home', at: 0 }))
    expect(takeOAuthReturn(1)).toBeNull()
  })
})
