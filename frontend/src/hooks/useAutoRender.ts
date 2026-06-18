import { useEffect, useRef, useState } from 'react'

export type AutoRenderState = 'idle' | 'rendering' | 'done' | 'error'

interface AutoRenderOpts<T> {
  /** The value already reflected in the preview at mount (e.g. the saved
   *  markdown). Gates the very first render so we don't re-render on mount. */
  initial: string
  /** When false, no auto-render is scheduled (e.g. empty content, or a manual
   *  op is in flight). */
  ready?: boolean
  /** Idle delay before rendering, ms. */
  delayMs?: number
  /** Performs the render (PUT + render POST). Returns data for `apply`. */
  render: (snapshot: string) => Promise<T>
  /** Applies the render result to component state. Skipped if a newer edit
   *  superseded this render. */
  apply: (result: T, snapshot: string) => void
}

/**
 * Debounced auto-render. After `value` stops changing for `delayMs`, runs
 * `render(value)` then `apply(result)`. Skips the initial value and any value
 * already rendered, and uses a sequence counter so a slow render's result is
 * discarded when a newer edit has superseded it (no stale overwrite). Mirrors
 * the timer-with-cleanup pattern in hooks/useJobAssessmentPolling.ts.
 */
export function useAutoRender<T>(value: string, opts: AutoRenderOpts<T>) {
  const { initial, ready = true, delayMs = 1200 } = opts
  const [state, setState] = useState<AutoRenderState>('idle')
  const lastRendered = useRef(initial)
  const seq = useRef(0)
  const mounted = useRef(true)
  // Keep the latest callbacks (they close over fresh props like template/job).
  const optsRef = useRef(opts)
  optsRef.current = opts

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    if (!ready) return
    if (!value.trim()) return
    if (value === lastRendered.current) return
    const id = window.setTimeout(async () => {
      const mySeq = ++seq.current
      setState('rendering')
      try {
        const result = await optsRef.current.render(value)
        if (mySeq !== seq.current || !mounted.current) return
        optsRef.current.apply(result, value)
        lastRendered.current = value
        setState('done')
      } catch {
        // Quiet failure: the manual render button stays as the recovery path.
        if (mySeq !== seq.current || !mounted.current) return
        setState('error')
      }
    }, delayMs)
    return () => window.clearTimeout(id)
  }, [value, ready, delayMs])

  return { state }
}
