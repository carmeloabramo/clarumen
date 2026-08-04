import { useEffect } from 'react'
import { trackSurfaceView, type TrackedSurface } from '../lib/track'

/**
 * Report a surface (and optional tab) view once per surface/tab change.
 * One call at the top of each instrumented page; tabbed pages pass their
 * live tab state so every tab switch is counted (both pages already
 * funnel desktop + mobile tab changes through a single setter).
 * Dedupe against StrictMode double-mounts lives in lib/track.ts.
 */
export function useSurfaceView(surface: TrackedSurface, tab?: string): void {
  useEffect(() => {
    trackSurfaceView(surface, tab)
  }, [surface, tab])
}
