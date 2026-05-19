import type { CoachStage } from '../types'

/** Returns the GROW stage of the most recent assistant message in a
 * thread, or `null` when no assistant turn exists yet OR the latest
 * assistant turn predates migration 0063 (no `stage` key). Mirrors
 * the backend's `CoachSession.current_stage` property; the frontend
 * derives client-side from the in-memory messages array rather than
 * trusting the server-supplied summary so a stale server response
 * just shows the prior stage one render late instead of breaking
 * the strip. */
export function lastAssistantStage(
  messages: ReadonlyArray<{ role: string; stage?: CoachStage | null }>,
): CoachStage | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i]
    if (m.role === 'assistant') return m.stage ?? null
  }
  return null
}
