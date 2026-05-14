import { useEffect, useState } from 'react'
import { api } from '../api'
import type { AccountSummary } from '../types'

export type { AccountSummary } from '../types'

let cached: AccountSummary | null = null
let inflight: Promise<AccountSummary> | null = null

async function fetchAccount(): Promise<AccountSummary> {
  if (cached) return cached
  if (inflight) return inflight
  inflight = api.get<AccountSummary>('/auth/me').then((a) => {
    cached = a
    inflight = null
    return a
  })
  return inflight
}

/**
 * Returns the current account, cached at module scope so concurrent callers
 * across the app don't refetch. Components that need the account language
 * preferences (TailoringView, CoverLetterView, Settings) all read through this.
 *
 * Call ``invalidateAccount()`` after a PATCH /auth/me or /accounts/me to force
 * a refresh on next read.
 */
export function useAccount(): { account: AccountSummary | null; loading: boolean } {
  const [account, setAccount] = useState<AccountSummary | null>(cached)
  const [loading, setLoading] = useState<boolean>(!cached)

  useEffect(() => {
    if (cached) {
      setAccount(cached)
      setLoading(false)
      return
    }
    let ignore = false
    fetchAccount()
      .then((a) => { if (!ignore) { setAccount(a); setLoading(false) } })
      .catch(() => { if (!ignore) { setLoading(false) } })
    return () => { ignore = true }
  }, [])

  return { account, loading }
}

export function invalidateAccount(next?: AccountSummary) {
  cached = next ?? null
}
