import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { Proposal } from '../components/CoachProposalsReview'

/**
 * Pending coach-proposal state shared by every page that mounts the
 * CoachProposalsPill + CoachProposalsReview pair. Extracted (P1) from the
 * byte-identical blocks in CareerBase and StrategyLibrary when /coach
 * became the third mount — the queue is account-global
 * (GET /coach/proposals?status=pending), so the fetch logic must stay
 * identical everywhere it appears.
 *
 * `proposals === null` means "not fetched yet" — hosts gate the pill on
 * `proposals && proposals.length > 0`, so nothing flashes during the
 * first load.
 */
export function useCoachProposals() {
  const [proposals, setProposals] = useState<Proposal[] | null>(null)
  const [loading, setLoading] = useState(false)

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      const list = await api.get<Proposal[]>('/coach/proposals?status=pending')
      setProposals(list)
    } catch {
      setProposals([])
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  return { proposals, loading, refresh }
}
