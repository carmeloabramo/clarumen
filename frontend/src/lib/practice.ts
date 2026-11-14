import { ApiError } from '../api'
import type { ClientLink, CoachLink, ShareFlags, ShareScope } from '../types'

/** Scope order is the order the UI always shows them in. */
export const SHARE_SCOPES: readonly ShareScope[] = [
  'share_profile',
  'share_strategy',
  'share_search',
] as const

export const NO_SHARING: ShareFlags = {
  share_profile: false,
  share_strategy: false,
  share_search: false,
}

/** Which scopes a link currently shares, in display order. */
export function sharedScopes(link: ShareFlags): ShareScope[] {
  return SHARE_SCOPES.filter((s) => link[s])
}

export function sharesNothing(link: ShareFlags): boolean {
  return sharedScopes(link).length === 0
}

/** Invitations awaiting the client's response. */
export function pendingInvites(links: CoachLink[]): CoachLink[] {
  return links.filter((l) => l.status === 'invited')
}

/** Coach list: live relationships first (active, then invited), then history,
 * each group newest invitation first. Never mutates. */
const STATUS_ORDER: Record<ClientLink['status'], number> = {
  active: 0,
  invited: 1,
  declined: 2,
  revoked: 3,
}
export function sortClients(clients: ClientLink[]): ClientLink[] {
  return [...clients].sort(
    (a, b) =>
      STATUS_ORDER[a.status] - STATUS_ORDER[b.status] ||
      b.invited_at.localeCompare(a.invited_at),
  )
}

export type InviteErrorKind =
  | 'already_linked'
  | 'declined'
  | 'self_invite'
  | 'invalid_email'
  | 'rate_limited'
  | 'unknown'

/** Classify a POST /practice/invites failure so the dialog can show a
 * specific message. 409s carry `detail.code`; 422 = bad email; 429 = limit. */
export function inviteErrorKind(e: unknown): InviteErrorKind {
  if (!(e instanceof ApiError)) return 'unknown'
  if (e.status === 409) {
    const code = (e.detail as { code?: unknown } | undefined)?.code
    if (code === 'already_linked' || code === 'declined' || code === 'self_invite') return code
    return 'unknown'
  }
  if (e.status === 422) return 'invalid_email'
  if (e.status === 429) return 'rate_limited'
  return 'unknown'
}

export function looksLikeEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim())
}
