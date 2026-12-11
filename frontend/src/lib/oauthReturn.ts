/** Where to send the user after login when they arrived on the OAuth consent
 * page signed out. The magic link usually opens in a new tab, so this uses
 * localStorage (not sessionStorage) and expires after 30 minutes. Only the
 * consent page's own path is accepted, so this can never become an open
 * redirect. */

const KEY = 'clarumen.oauthReturn'
const TTL_MS = 30 * 60 * 1000
const PREFIX = '/oauth/authorize?'

export function isConsentPath(path: string): boolean {
  return path.startsWith(PREFIX) && !path.includes('//') && !/[\r\n]/.test(path)
}

export function saveOAuthReturn(path: string, now: number = Date.now()): void {
  if (!isConsentPath(path)) return
  try {
    localStorage.setItem(KEY, JSON.stringify({ path, at: now }))
  } catch {
    /* storage blocked: the user can start the connection again */
  }
}

export function takeOAuthReturn(now: number = Date.now()): string | null {
  let raw: string | null = null
  try {
    raw = localStorage.getItem(KEY)
    localStorage.removeItem(KEY)
  } catch {
    return null
  }
  if (!raw) return null
  try {
    const { path, at } = JSON.parse(raw) as { path?: unknown; at?: unknown }
    if (typeof path !== 'string' || typeof at !== 'number') return null
    if (now - at > TTL_MS || !isConsentPath(path)) return null
    return path
  } catch {
    return null
  }
}
