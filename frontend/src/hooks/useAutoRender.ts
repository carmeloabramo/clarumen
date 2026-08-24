import { useCallback, useEffect, useRef, useState } from 'react'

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
 *
 * Returns `markRendered` alongside the state — see its docstring below. Any
 * caller that writes SERVER-produced markdown into `value` must call it, or
 * the debounce re-renders content the server already rendered.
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

  /**
   * Declare `rendered` as already reflected in the preview, without running a
   * render.
   *
   * Callers use this when markdown arrives from the SERVER together with a PDF
   * the server already rendered (tailor, condense, explicit Prepare PDF).
   * Without it `lastRendered` still holds the mount-time markdown, so
   * server-written content is indistinguishable from user typing and the
   * debounce fires a redundant PUT + WeasyPrint layout + R2 write ~1.2s after
   * every tailoring flow ends.
   *
   * Bumping `seq` is not incidental: an auto-render may already be in flight
   * (`ready` gates scheduling, not a request that already left), and its page
   * count is stale the moment the server writes new markdown. The bump makes
   * that in-flight result fail its own `mySeq !== seq.current` check.
   */
  const markRendered = useCallback((rendered: string) => {
    lastRendered.current = rendered
    seq.current++
  }, [])

  return { state, markRendered }
}
