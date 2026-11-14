import { ApiError } from '../api'

/** Where to land after entering or switching to a sample person. The coach
 * lands on their client list; everyone else on Today. */
export function demoLandingPath(key: string): string {
  return key === 'coach' ? '/practice' : '/home'
}

/** Where to go after leaving demo: back to the admin page if the admin
 * session was restored, otherwise to sign-in. */
export function demoExitPath(restored: boolean): string {
  return restored ? '/admin/demo' : '/login'
}

/** True for the admin endpoints' "recent sign-in required" 403. */
export function isReauthRequired(e: unknown): boolean {
  return e instanceof ApiError && e.status === 403 && e.message === 'reauth_required'
}

/** True when the API refused an action because the account is a sample one. */
export function isDemoAccountError(e: unknown): boolean {
  if (!(e instanceof ApiError) || e.status !== 403) return false
  const d = e.detail as { code?: unknown } | undefined
  return d?.code === 'demo_account'
}
