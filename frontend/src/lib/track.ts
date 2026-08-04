import { api } from '../api'

/**
 * First-party surface-view telemetry (P4 "measure before cutting").
 *
 * Mirrors the backend's closed vocabulary — `Surface` Literal +
 * SURFACE_TABS allowlist in backend/app/api/funnel.py; a mismatched
 * surface/tab 422s silently (fire-and-forget), so keep the union and the
 * per-page call sites in lockstep (pinned server-side by
 * test_surface_view.py).
 *
 * Privacy contract: authenticated-only (the cookie rides the same-origin
 * POST), stored first-party in the in-house events table, rendered only
 * as aggregates in /admin/analytics, anonymised at 90 days by the
 * retention sweep. No cookies of its own, no third-party SDK.
 */
export type TrackedSurface =
  | 'home'
  | 'coach'
  | 'career_base'
  | 'strategy'
  | 'board'
  | 'job_detail'
  | 'personality'
  | 'programs'
  | 'help'
  | 'coach_session_view'

// Module-level dedupe: StrictMode double-mounts effects in dev, and rapid
// re-renders of a tabbed page can re-fire the same view. Same key within
// the window → one POST.
let lastKey: string | null = null
let lastAt = 0
const DEDUPE_WINDOW_MS = 2000

export function trackSurfaceView(surface: TrackedSurface, tab?: string): void {
  const key = `${surface}:${tab ?? ''}`
  const now = Date.now()
  if (key === lastKey && now - lastAt < DEDUPE_WINDOW_MS) return
  lastKey = key
  lastAt = now
  // Fire-and-forget — a failed telemetry POST must never surface to the
  // user (same contract as the upgrade-click emit in Billing.tsx).
  api.post('/funnel/surface-view', { surface, tab: tab ?? null }).catch(() => {})
}
