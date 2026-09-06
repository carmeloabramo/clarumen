import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { CoachMemory } from '../types'

export type MemoryLoadState = 'loading' | 'ready' | 'empty' | 'error'

/**
 * Per-context coach memory (plan Step 2, 2026-09-06). Same shape as
 * useCoachProposals: `refresh()` after every mutation. 404 = no closed
 * session yet for this context → 'empty' (the add row still renders, so
 * "tell the coach something" works before the first close).
 */
export function useCoachMemory(context: string) {
  const [memory, setMemory] = useState<CoachMemory | null>(null)
  const [state, setState] = useState<MemoryLoadState>('loading')

  const refresh = useCallback(async () => {
    try {
      const data = await api.get<CoachMemory>(`/coach/memory?context=${encodeURIComponent(context)}`)
      setMemory(data)
      setState('ready')
    } catch (err: unknown) {
      const status =
        err && typeof err === 'object' && 'status' in err ? (err as { status?: number }).status : undefined
      if (status === 404) {
        setMemory(null)
        setState('empty')
      } else {
        setState('error')
      }
    }
  }, [context])

  useEffect(() => {
    let cancelled = false
    setState('loading')
    refresh().then(() => { if (cancelled) return })
    return () => { cancelled = true }
  }, [refresh])

  return { memory, state, refresh }
}
