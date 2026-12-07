import { BASE } from '../api'
import type { CoachStage } from '../types'

/** Possible events emitted by the coach turn streaming endpoint
 * (`POST /coach/sessions/{id}/message`). The wire format is SSE:
 * `event: <name>\ndata: <json>\n\n`. */
export type CoachStreamEvent =
  | { kind: 'delta'; text: string }
  | {
      kind: 'done'
      stage: CoachStage
      messageIndex: number
      title: string | null
      /** True when Anthropic returned stop_reason='max_tokens' — the
       * assistant turn was cut off mid-response. Backend persists the
       * partial text anyway; UI shows a small inline notice on the
       * affected bubble so the user knows to rephrase or ask for a
       * shorter answer. Defaults to false when absent (older backend
       * builds that pre-date the truncation wire). */
      truncated: boolean
      /** Playback mode (Admin -> Settings): the coach has enough to reflect
       * back directions; the client starts the synthesis with trigger=auto.
       * False when absent (older backend or switch off). */
      ready: boolean
    }
  // scope + renews_at: set on budget refusals (BudgetExceeded.payload, 0283).
  | { kind: 'error'; code: string; message: string; scope?: string; renews_at?: string }

/** Streams a coach turn from the backend. Yields events as Anthropic
 * deltas arrive; the final yield is either `done` (success, with the
 * parsed stage + persisted message index + current session title) or
 * `error` (mid-stream or pre-stream failure).
 *
 * Cancellation: pass an AbortSignal. When `signal.aborted` flips true,
 * the underlying `fetch` body reader is cancelled; the server detects
 * the disconnect via `request.is_disconnected()` and exits its async
 * generator without persisting. No partial state on either side.
 *
 * Bypasses `api.ts` because that client wraps every response with
 * `res.json()` and we need raw access to `res.body.getReader()` for
 * SSE parsing. Cookie/auth still works because `credentials: 'include'`
 * matches what the shared client uses (cross-origin API in production). */
export async function* streamCoachMessage(
  sessionId: string,
  content: string,
  signal: AbortSignal,
): AsyncGenerator<CoachStreamEvent> {
  let response: Response
  try {
    response = await fetch(`${BASE}/coach/sessions/${sessionId}/message`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({ content }),
      signal,
    })
  } catch (err) {
    if (signal.aborted) return
    // Network error before the response headers came back — surface
    // as a synthetic error event so the consumer can render the same
    // banner shape as a server-side LLMError.
    yield {
      kind: 'error',
      code: 'network',
      message: err instanceof Error ? err.message : 'Network error',
    }
    return
  }

  // Pre-stream guards (turn cap, off-topic, session-cap, auth) return
  // JSON status responses, not SSE. Translate those to a synthetic
  // error event matching the existing coachErrors.ts shape.
  if (!response.ok) {
    let detail: unknown = null
    try {
      detail = await response.json()
    } catch {
      // Body wasn't JSON — fall through with detail=null.
    }
    const detailObj =
      detail && typeof detail === 'object' && 'detail' in detail
        ? (detail as { detail: unknown }).detail
        : detail
    const code =
      detailObj && typeof detailObj === 'object' && 'code' in detailObj
        ? String((detailObj as { code: unknown }).code)
        : `http_${response.status}`
    const message =
      detailObj && typeof detailObj === 'object' && 'message' in detailObj
        ? String((detailObj as { message: unknown }).message)
        : `Request failed (${response.status})`
    yield { kind: 'error', code, message, ...budgetFields(detailObj) }
    return
  }

  if (!response.body) {
    yield { kind: 'error', code: 'no_body', message: 'Empty response body' }
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  try {
    while (true) {
      if (signal.aborted) {
        await reader.cancel().catch(() => null)
        return
      }
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // SSE frames are separated by a blank line (`\n\n`). Parse and
      // emit one frame at a time; partial trailing frames stay in
      // the buffer for the next iteration.
      let separator = buffer.indexOf('\n\n')
      while (separator !== -1) {
        const frame = buffer.slice(0, separator)
        buffer = buffer.slice(separator + 2)
        separator = buffer.indexOf('\n\n')

        let eventName: string | null = null
        let dataPayload = ''
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) {
            eventName = line.slice('event:'.length).trim()
          } else if (line.startsWith('data:')) {
            // SSE allows multi-line `data:` fields; the spec says to
            // join successive payloads with `\n`. The backend always
            // emits a single-line JSON payload so this is inert in
            // practice, but the spec-conformant join future-proofs
            // against any proxy that might split a frame across lines.
            const piece = line.slice('data:'.length).trim()
            dataPayload += dataPayload ? '\n' + piece : piece
          }
          // Other SSE field prefixes (id:, retry:, :comment) are
          // ignored — we don't use them.
        }
        if (!eventName) continue
        let parsed: unknown
        try {
          parsed = dataPayload ? JSON.parse(dataPayload) : {}
        } catch {
          // Malformed frame — skip silently rather than break the
          // whole stream. The next frame may be well-formed.
          continue
        }
        if (eventName === 'delta' && parsed && typeof parsed === 'object' && 'text' in parsed) {
          yield { kind: 'delta', text: String((parsed as { text: unknown }).text ?? '') }
        } else if (eventName === 'done' && parsed && typeof parsed === 'object') {
          const p = parsed as {
            stage?: unknown
            message_index?: unknown
            title?: unknown
            truncated?: unknown
            ready?: unknown
          }
          yield {
            kind: 'done',
            stage: (p.stage as CoachStage) ?? 'other',
            messageIndex: typeof p.message_index === 'number' ? p.message_index : -1,
            title: typeof p.title === 'string' ? p.title : null,
            // Defaults to false so a missing field (older backend) is
            // treated as "not truncated" rather than crashing the consumer.
            truncated: p.truncated === true,
            ready: p.ready === true,
          }
        } else if (eventName === 'error' && parsed && typeof parsed === 'object') {
          const p = parsed as { code?: unknown; message?: unknown; scope?: unknown; renews_at?: unknown }
          yield {
            kind: 'error',
            code: typeof p.code === 'string' ? p.code : 'unknown',
            message: typeof p.message === 'string' ? p.message : 'Unknown error',
            ...budgetFields(p),
          }
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => null)
  }
}

/** Events emitted by the coach synthesis streaming endpoint
 * (`POST /coach/sessions/{id}/synthesize`). Wire format is SSE,
 * same shape as `streamCoachMessage` events.
 *
 * Synthesis is JSON, not user-facing prose, so `delta` events exist
 * purely to keep the proxy connection alive during the 90-250s LLM
 * call. Consumers should **discard** delta content (it would just be
 * partial JSON). Only the `done` event matters for display — it
 * carries the full updated session payload with the parsed synthesis
 * embedded.
 *
 * Generic on `TSession` so each caller (CareerCoach / OfferDecisionView /
 * PromotionCoachView / NegotiationCoachView) can supply its own session
 * type — there is no shared `CoachSession` type in the frontend today;
 * each page defines its own. */
export type CoachSynthesisStreamEvent<TSession> =
  | { kind: 'delta'; text: string }
  | { kind: 'done'; session: TSession }
  // scope + renews_at: set on budget refusals (BudgetExceeded.payload, 0283).
  | { kind: 'error'; code: string; message: string; scope?: string; renews_at?: string }

/** Streams a coach synthesis from the backend. Replaces the prior
 * `api.post('/coach/sessions/{id}/synthesize', {})` sync call —
 * synchronous synthesis behind a reverse proxy was structurally
 * fragile against timeout cascades (see seven 2026-06-01 ADRs in
 * `docs/13-decisions.md`). Streaming keeps the proxy alive with real
 * bytes throughout the LLM call.
 *
 * Yields events until either `done` (success, with the persisted
 * session payload) or `error` (mid-stream LLMError, insufficient
 * depth, budget exceeded, or pre-stream failure).
 *
 * Cancellation: pass an AbortSignal. When `signal.aborted` flips
 * true, the underlying fetch body reader is cancelled; the server
 * detects the disconnect via `request.is_disconnected()` and exits
 * the async generator without committing. `call_stream`'s `finally`
 * still records usage with whatever tokens accumulated.
 *
 * Bypasses `api.ts` for the same reason `streamCoachMessage` does —
 * we need raw `res.body.getReader()` access for SSE parsing. Cookie
 * auth still works because `credentials: 'include'` matches the
 * shared client (cross-origin API in production). */
export async function* streamCoachSynthesis<TSession>(
  sessionId: string,
  signal: AbortSignal,
  /** How it was started: `auto` keeps the session in chat (playback mode),
   * `offer` = inline offer card, `button` = side button (server default). */
  trigger: 'auto' | 'offer' | 'button' = 'button',
): AsyncGenerator<CoachSynthesisStreamEvent<TSession>> {
  let response: Response
  try {
    response = await fetch(`${BASE}/coach/sessions/${sessionId}/synthesize?trigger=${trigger}`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({}),
      signal,
    })
  } catch (err) {
    if (signal.aborted) return
    yield {
      kind: 'error',
      code: 'network',
      message: err instanceof Error ? err.message : 'Network error',
    }
    return
  }

  // Pre-stream guards (404, auth) return JSON status responses, not SSE.
  if (!response.ok) {
    let detail: unknown = null
    try {
      detail = await response.json()
    } catch {
      // Body wasn't JSON — fall through.
    }
    const detailObj =
      detail && typeof detail === 'object' && 'detail' in detail
        ? (detail as { detail: unknown }).detail
        : detail
    const code =
      detailObj && typeof detailObj === 'object' && 'code' in detailObj
        ? String((detailObj as { code: unknown }).code)
        : `http_${response.status}`
    const message =
      detailObj && typeof detailObj === 'object' && 'message' in detailObj
        ? String((detailObj as { message: unknown }).message)
        : `Request failed (${response.status})`
    yield { kind: 'error', code, message, ...budgetFields(detailObj) }
    return
  }

  if (!response.body) {
    yield { kind: 'error', code: 'no_body', message: 'Empty response body' }
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  try {
    while (true) {
      if (signal.aborted) {
        await reader.cancel().catch(() => null)
        return
      }
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let separator = buffer.indexOf('\n\n')
      while (separator !== -1) {
        const frame = buffer.slice(0, separator)
        buffer = buffer.slice(separator + 2)
        separator = buffer.indexOf('\n\n')

        let eventName: string | null = null
        let dataPayload = ''
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) {
            eventName = line.slice('event:'.length).trim()
          } else if (line.startsWith('data:')) {
            const piece = line.slice('data:'.length).trim()
            dataPayload += dataPayload ? '\n' + piece : piece
          }
        }
        if (!eventName) continue
        let parsed: unknown
        try {
          parsed = dataPayload ? JSON.parse(dataPayload) : {}
        } catch {
          continue
        }
        if (eventName === 'delta' && parsed && typeof parsed === 'object' && 'text' in parsed) {
          yield {
            kind: 'delta',
            text: String((parsed as { text: unknown }).text ?? ''),
          }
        } else if (eventName === 'done' && parsed && typeof parsed === 'object' && 'session' in parsed) {
          yield {
            kind: 'done',
            session: (parsed as { session: TSession }).session,
          }
        } else if (eventName === 'error' && parsed && typeof parsed === 'object') {
          const p = parsed as { code?: unknown; message?: unknown; scope?: unknown; renews_at?: unknown }
          yield {
            kind: 'error',
            code: typeof p.code === 'string' ? p.code : 'unknown',
            message: typeof p.message === 'string' ? p.message : 'Unknown error',
            ...budgetFields(p),
          }
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => null)
  }
}

/** The budget-refusal fields of an error payload, when present (0283), so
 * the banner can name which limit was reached and when it renews. */
function budgetFields(p: unknown): { scope?: string; renews_at?: string } {
  if (!p || typeof p !== 'object') return {}
  const o = p as { scope?: unknown; renews_at?: unknown }
  return {
    ...(typeof o.scope === 'string' ? { scope: o.scope } : {}),
    ...(typeof o.renews_at === 'string' ? { renews_at: o.renews_at } : {}),
  }
}
