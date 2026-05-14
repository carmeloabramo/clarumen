import i18n from '../i18n'
import { ApiError } from '../api'

export type CoachErrorKind =
  | 'off_topic'
  | 'session_cap'
  | 'budget_exceeded'
  | 'too_long'
  | 'insufficient_depth'
  | 'generic'

export type CoachError = { kind: CoachErrorKind; message: string }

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
      return {
        kind: 'budget_exceeded',
        message: detail.message ?? i18n.t('careerCoach.errors.budgetExceededDefault'),
      }
    }
    if (e.status === 422 && detail?.code === 'off_topic') {
      return {
        kind: 'off_topic',
        message: detail.message ?? i18n.t('careerCoach.errors.offTopicDefault'),
      }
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
