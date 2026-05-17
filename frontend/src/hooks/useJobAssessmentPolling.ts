import { useEffect, useRef } from 'react'
import { api } from '../api'
import type { JobDetail } from '../types'

const POLL_INTERVAL_MS = 4000

/**
 * Poll `/jobs/{id}` while the assessment is in-flight.
 *
 * The backend auto-fires assessment as a BackgroundTask on POST /jobs
 * and on manual refresh. Rows progress pending → running → succeeded
 * | failed. This hook polls the detail endpoint every 4s while the
 * status is non-terminal, then stops on succeeded / failed.
 *
 * Caller provides `currentStatus` so the hook can decide whether to
 * start polling at all — opening a job with `succeeded` status incurs
 * no polling overhead.
 *
 * `onUpdate` fires every time we fetch a fresh detail, regardless of
 * whether the status changed. Caller is responsible for diffing.
 *
 * Cleanup: the timer is cancelled on unmount or when the dependency
 * `jobId` changes. The component will re-mount on a route swap, which
 * cleans up the previous timer.
 */
export function useJobAssessmentPolling(
  jobId: string | undefined,
  currentStatus: JobDetail['assessment_status'] | undefined,
  onUpdate: (job: JobDetail) => void,
): void {
  // We hold the onUpdate callback in a ref so that callers don't have
  // to memoise it; the effect's dep array stays minimal.
  const onUpdateRef = useRef(onUpdate)
  useEffect(() => {
    onUpdateRef.current = onUpdate
  }, [onUpdate])

  useEffect(() => {
    if (!jobId) return
    if (currentStatus !== 'pending' && currentStatus !== 'running') return

    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | null = null

    const tick = async () => {
      if (cancelled) return
      try {
        const fresh = await api.get<JobDetail>(`/jobs/${jobId}`)
        if (cancelled) return
        onUpdateRef.current(fresh)
        if (fresh.assessment_status === 'pending' || fresh.assessment_status === 'running') {
          timer = setTimeout(tick, POLL_INTERVAL_MS)
        }
      } catch {
        // Network blip: schedule the next attempt at 2× the normal
        // interval. The next successful tick resets back to the 4s
        // baseline (the success branch above always schedules at
        // POLL_INTERVAL_MS), so a flapping network alternates between
        // 4s and 8s rather than backing off indefinitely. Failure to
        // poll is not a user-facing event — the next manual interaction
        // will re-render with fresh state.
        if (!cancelled) timer = setTimeout(tick, POLL_INTERVAL_MS * 2)
      }
    }

    timer = setTimeout(tick, POLL_INTERVAL_MS)
    return () => {
      cancelled = true
      if (timer) clearTimeout(timer)
    }
  }, [jobId, currentStatus])
}
