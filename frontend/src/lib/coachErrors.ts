import i18n from '../i18n'
import { ApiError } from '../api'
import { parseQuotaError } from './quotaErrors'
import { budgetMessageFromDetail } from './budgetErrors'

export type CoachErrorKind =
  | 'off_topic'
  | 'app_help'
  | 'session_cap'
  | 'budget_exceeded'
  | 'too_long'
  | 'insufficient_depth'
  | 'synthesis_truncated'
  | 'distress_detected'
  | 'quota_exceeded'
  | 'generic'

export type CoachError = { kind: CoachErrorKind; message: string }

/** Off-topic refusals carry only `code` + `reason`; the wording lives here
 * so it is translated. `app_help` (how-to questions about the app) is not a
 * refusal: it renders as a help card pointing to /help. */
export function offTopicError(reason: string | undefined): CoachError {
  if (reason === 'app_help') {
    return { kind: 'app_help', message: i18n.t('careerCoach.errors.appHelp') }
  }
  if (reason === 'meta_question') {
    return { kind: 'off_topic', message: i18n.t('careerCoach.errors.offTopicMeta') }
  }
  return { kind: 'off_topic', message: i18n.t('careerCoach.errors.offTopic') }
}

/** Map a raw exception from a /coach API call into a structured error
 * the UI can render with the right tone (amber for off-topic advisory,
 * neutral for budget-exceeded informational, red+action for session cap).
 * Used by both the dedicated /coach page and the floating coach panel so
 * the guardrail semantics stay contractual with the backend's structured
 * error codes across every surface that talks to the coach. */
export function parseCoachError(e: unknown): CoachError {
  if (e instanceof ApiError) {
    const detail = e.detail as { code?: string; message?: string } | undefined
    if (e.status === 429 && detail?.code === 'session_cap') {
      return {
        kind: 'session_cap',
        message: detail.message ?? i18n.t('careerCoach.errors.sessionCapDefault'),
      }
    }
    if (e.status === 429 && detail?.code === 'budget_exceeded') {
      return { kind: 'budget_exceeded', message: budgetMessageFromDetail(detail) ?? i18n.t('budget.daily') }
    }
    // Free-tier synthesis quota. Distinct from the suspension 402 that
    // `require_good_standing` returns — branch on the code, never the status.
    if (e.status === 402 && detail?.code === 'quota_exceeded') {
      return {
        kind: 'quota_exceeded',
        message: parseQuotaError(e)?.message ?? i18n.t('quota.limits.coach_sessions', { limit: 1, used: 1 }),
      }
    }
    if (e.status === 422 && detail?.code === 'off_topic') {
      return offTopicError((detail as { reason?: string }).reason)
    }
    if (e.status === 400 && detail?.code === 'insufficient_depth') {
      return {
        kind: 'insufficient_depth',
        message: detail.message ?? i18n.t('careerCoach.errors.insufficientDepthDefault'),
      }
    }
    if (e.status === 422) {
      return { kind: 'too_long', message: i18n.t('careerCoach.errors.tooLong') }
    }
  }
  return {
    kind: 'generic',
    message: e instanceof Error ? e.message : i18n.t('careerCoach.errors.genericFallback'),
  }
}

/** Map an SSE `event: error` payload from the streaming coach endpoint
 * (`POST /coach/sessions/{id}/message`) into the same `CoachError`
 * shape `parseCoachError` produces for sync exceptions. Lets both
 * code paths feed the same `setError` state + render the same
 * `<CoachErrorBanner>` without dual rendering branches. */
export function coachErrorFromStream(ev: { code: string; message: string; scope?: string; renews_at?: string }): CoachError {
  if (ev.code === 'session_cap') {
    return { kind: 'session_cap', message: ev.message || i18n.t('careerCoach.errors.sessionCapDefault') }
  }
  if (ev.code === 'budget_exceeded') {
    // scope + renews_at ride along on the SSE payload (BudgetExceeded.payload).
    return { kind: 'budget_exceeded', message: budgetMessageFromDetail(ev) ?? i18n.t('budget.daily') }
  }
  if (ev.code === 'off_topic') {
    return offTopicError((ev as { reason?: string }).reason)
  }
  if (ev.code === 'synthesis_truncated') {
    // Backend sends an empty message by design — the localized default
    // here is the user-facing copy (retry guidance).
    return { kind: 'synthesis_truncated', message: ev.message || i18n.t('careerCoach.errors.synthesisTruncated') }
  }
  if (ev.code === 'insufficient_depth') {
    // 2026-06-01: synthesis-stream Phase 3 ship now emits insufficient_depth
    // over SSE instead of as a sync 400. The message is the per-context
    // depth_message built server-side (v3 user_hint when available, static
    // fallback otherwise) — pass through verbatim rather than overriding
    // with a generic i18n string.
    return { kind: 'insufficient_depth', message: ev.message || i18n.t('careerCoach.errors.insufficientDepthDefault') }
  }
  if (ev.code === 'quota_exceeded') {
    // Free-tier synthesis limit. Reaches the SSE path because the 402 is
    // raised in synthesize's pre-stream guard, and coachStream forwards any
    // structured `code` from a non-OK pre-stream response. Not an error — the
    // banner renders it with an upgrade CTA rather than in destructive red.
    return { kind: 'quota_exceeded', message: ev.message || i18n.t('quota.limits.coach_sessions', { limit: 1, used: 1 }) }
  }
  if (ev.code === 'distress_detected') {
    // 2026-06-17: backend distress-detection (Haiku safety classifier) emits
    // this code when the user's input suggests a crisis. The server-provided
    // message contains localised crisis resources — render it verbatim rather
    // than overriding with generic copy (the backend owns the safe-messaging
    // content). Mirror the insufficient_depth pass-through pattern.
    return { kind: 'distress_detected', message: ev.message }
  }
  return { kind: 'generic', message: ev.message || i18n.t('careerCoach.errors.genericFallback') }
}
