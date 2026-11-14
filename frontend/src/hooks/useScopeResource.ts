import { useEffect, useState } from 'react'
import { isNotShared } from '@/lib/practice'

export type ScopeResource<T> =
  | { status: 'idle' }
  | { status: 'ok'; data: T }
  | { status: 'gone' }
  | { status: 'error' }

/** Fetch one scope's detail once `enabled` turns true (the tab was opened AND
 * the scope is shared). `load` and `onGone` must be referentially stable.
 * A 404 means the client stopped sharing: `onGone` lets the page refetch the
 * overview so the chips and brief catch up. `idle` while enabled = loading. */
export function useScopeResource<T>(
  enabled: boolean,
  load: () => Promise<T>,
  onGone: () => void,
): { state: ScopeResource<T>; retry: () => void } {
  const [state, setState] = useState<ScopeResource<T>>({ status: 'idle' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!enabled) return
    let ignore = false
    load()
      .then((data) => { if (!ignore) setState({ status: 'ok', data }) })
      .catch((e) => {
        if (ignore) return
        if (isNotShared(e)) {
          setState({ status: 'gone' })
          onGone()
        } else setState({ status: 'error' })
      })
    return () => { ignore = true }
  }, [enabled, attempt, load, onGone])

  const retry = () => {
    setState({ status: 'idle' })
    setAttempt((n) => n + 1)
  }
  return { state, retry }
}
