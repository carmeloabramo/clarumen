/**
 * Centralised localStorage dismiss-flag helpers.
 *
 * Background: the codebase had four independent dismiss patterns
 * (WelcomeBanner, Home coach nudge, CareerBase enrich nudge, CareerBase
 * optimizer intro) using slightly different shapes — bare `localStorage`
 * vs `window.localStorage`, some with `typeof window !== 'undefined'`
 * guards, some without; stored values ranging from ISO timestamps to the
 * literal string `'1'`. The B17 postmortem (docs/13-decisions.md,
 * 2026-05-27) captured this as a fifth-instance-imminent risk.
 *
 * These helpers standardise the three things that mattered: the SSR /
 * non-browser guard (`typeof window`), the private-mode try/catch (some
 * browsers throw on getItem/setItem), and the "set" shape (ISO timestamp
 * so a future migration can read when the user dismissed).
 *
 * Read semantics: ``isFlagSet`` returns true when any non-null value is
 * stored. Forward-compatible with the legacy `'1'` shape used by the
 * Home coach nudge — existing dismissed state is preserved across the
 * migration.
 */

const isLocalStorageAvailable = (): boolean =>
  typeof window !== 'undefined' && typeof window.localStorage !== 'undefined'

export function getLocalFlag(key: string): string | null {
  if (!isLocalStorageAvailable()) return null
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

export function setLocalFlag(key: string, value?: string): void {
  if (!isLocalStorageAvailable()) return
  try {
    window.localStorage.setItem(key, value ?? new Date().toISOString())
  } catch {
    // Private-mode browser or quota exceeded — caller hides the surface
    // anyway via the post-set state update, so swallowing is correct.
  }
}

export function clearLocalFlag(key: string): void {
  if (!isLocalStorageAvailable()) return
  try {
    window.localStorage.removeItem(key)
  } catch {
    // ignore
  }
}

/**
 * True when any non-null value is stored at ``key``. Use for "has the
 * user dismissed this once-per-device surface?" reads.
 */
export function isFlagSet(key: string): boolean {
  return getLocalFlag(key) !== null
}
