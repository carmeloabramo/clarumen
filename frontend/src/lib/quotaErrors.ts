import { ApiError } from '../api'
import i18n from '../i18n'

/** The four metered actions. Mirrors `QuotaKind` in
 * `backend/app/services/quotas.py` — the backend sends this in the 402 body
 * so the UI can name the specific wall instead of a generic upsell. */
export type QuotaKind = 'jobs' | 'apps' | 'coach_sessions' | 'cv_uploads'

export type QuotaError = {
  kind: QuotaKind | null
  /** Units already consumed this calendar month. */
  used: number | null
  /** The free-tier ceiling that was hit. */
  limit: number | null
  /** Ready-to-render sentence naming what ran out and when it resets. */
  message: string
}

/**
 * Recognise a free-tier quota 402 and turn it into something renderable.
 *
 * **Why this exists rather than a status check:** two unrelated conditions
 * return 402. `deps.require_good_standing` returns one for a *suspended*
 * account, and `quotas.reserve_quota` returns one for a *free-tier limit*.
 * They need opposite UI — a suspension is "contact us", a quota is "upgrade".
 * The backend disambiguates with `detail.code === 'quota_exceeded'`
 * (`deps._quota_detail`), so branch on that, never on the status alone.
 *
 * Returns `null` for anything that is not a quota trip, so callers can fall
 * through to their existing error handling unchanged.
 */
export function parseQuotaError(e: unknown): QuotaError | null {
  if (!(e instanceof ApiError) || e.status !== 402) return null
  const detail = e.detail as
    | { code?: string; kind?: string; used?: number; limit?: number }
    | undefined
  if (detail?.code !== 'quota_exceeded') return null

  const kind = (detail.kind ?? null) as QuotaKind | null
  const used = typeof detail.used === 'number' ? detail.used : null
  const limit = typeof detail.limit === 'number' ? detail.limit : null

  // Per-kind copy names the actual wall ("1 tailored application this month")
  // rather than a generic upsell — a specific limit is far easier to weigh an
  // upgrade against.
  //
  // Keys are spelled out as literals rather than built as
  // `quota.limits.${kind}`: i18n keys are typed in this project, so a computed
  // key fails the build. That is a feature here — adding a QuotaKind without
  // its copy is a compile error, not a blank banner in production.
  const opts = { used: used ?? 0, limit: limit ?? 0 }
  const message =
    kind === 'jobs' ? i18n.t('quota.limits.jobs', opts)
    : kind === 'apps' ? i18n.t('quota.limits.apps', opts)
    : kind === 'coach_sessions' ? i18n.t('quota.limits.coach_sessions', opts)
    : kind === 'cv_uploads' ? i18n.t('quota.limits.cv_uploads', opts)
    : i18n.t('quota.limits.generic')

  return { kind, used, limit, message }
}

/** True when the error is a free-tier quota trip. Convenience for call sites
 * that only need to branch, not render. */
export function isQuotaError(e: unknown): boolean {
  return parseQuotaError(e) !== null
}
