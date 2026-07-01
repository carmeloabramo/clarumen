import type { AdminAccount } from '../pages/admin/AdminAccounts'

export type SortKey =
  | 'name'
  | 'email'
  | 'created_at'
  | 'llm_calls_30d'
  | 'llm_cost_cents_30d'
  | 'jobs_total'
  | 'last_active_at'
  | 'subscription_status'
  | 'is_admin'

export type SortDir = 'asc' | 'desc'

const STRING_KEYS: Record<'name' | 'email' | 'subscription_status', true> = {
  name: true,
  email: true,
  subscription_status: true,
}

/**
 * Returns a NEW sorted array (never mutates — `accounts` is React state).
 * `sortKey === null` returns the array as-is, preserving the backend's
 * `created_at` order until the user clicks a header.
 */
export function sortAccounts(
  accounts: AdminAccount[],
  sortKey: SortKey | null,
  sortDir: SortDir
): AdminAccount[] {
  if (!sortKey) return accounts
  const dir = sortDir === 'asc' ? 1 : -1

  return [...accounts].sort((a, b) => {
    if (sortKey === 'last_active_at') {
      // Nulls sink to the bottom regardless of direction — "never active"
      // isn't a low value on the timeline, it's an absence of one.
      if (a.last_active_at === b.last_active_at) return 0
      if (a.last_active_at === null) return 1
      if (b.last_active_at === null) return -1
      return dir * (new Date(a.last_active_at).getTime() - new Date(b.last_active_at).getTime())
    }
    if (sortKey === 'created_at') {
      return dir * (new Date(a.created_at).getTime() - new Date(b.created_at).getTime())
    }
    if (sortKey === 'is_admin') {
      return dir * (Number(a.is_admin) - Number(b.is_admin))
    }
    if (sortKey in STRING_KEYS) {
      const key = sortKey as keyof typeof STRING_KEYS
      return dir * a[key].localeCompare(b[key], undefined, { sensitivity: 'base' })
    }
    const key = sortKey as 'llm_calls_30d' | 'llm_cost_cents_30d' | 'jobs_total'
    return dir * (a[key] - b[key])
  })
}
