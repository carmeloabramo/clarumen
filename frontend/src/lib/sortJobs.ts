import type { Job } from '../types'

/**
 * Kanban sort options (2026-06-06). Each option bakes its natural
 * direction — no separate asc/desc toggle (every field here has one
 * obviously useful direction; a direction control would double the menu
 * for no real workflow). Adding an option = one entry here + one
 * comparator case below + a `SORT_OPTION_KEYS` entry on the page + four
 * locale strings.
 */
export const SORT_OPTIONS = ['date_desc', 'fit_desc', 'title_asc'] as const
export type SortOption = (typeof SORT_OPTIONS)[number]

export const DEFAULT_SORT: SortOption = 'date_desc'

export function isSortOption(v: string | null): v is SortOption {
  return v !== null && (SORT_OPTIONS as readonly string[]).includes(v)
}

/**
 * Returns a NEW sorted array (never mutates — `jobs` is React state).
 *
 * Rules shared by every option:
 * - nulls sink to the bottom regardless of direction: an unassessed job
 *   (fit_score null) is "unknown", not "low fit" — it must not outrank
 *   or interleave with scored cards.
 * - stable tiebreaker is created_at desc, so equal-scored (and all-null)
 *   groups keep a deterministic newest-first order and cards don't
 *   jitter between renders.
 */
export function sortJobs(jobs: Job[], opt: SortOption): Job[] {
  const byNewest = (a: Job, b: Job) =>
    new Date(b.created_at).getTime() - new Date(a.created_at).getTime()

  return [...jobs].sort((a, b) => {
    switch (opt) {
      case 'date_desc':
        return byNewest(a, b)
      case 'title_asc': {
        // Locale-agnostic, accent/case-insensitive collation: deterministic
        // across the EN/IT/ES/FR user locales ("Ingénieur" sorts with
        // "Ingenieur" instead of varying by browser locale).
        const cmp = (a.title ?? '').localeCompare(b.title ?? '', undefined, {
          sensitivity: 'base',
        })
        return cmp !== 0 ? cmp : byNewest(a, b)
      }
      case 'fit_desc': {
        if (a.fit_score === null && b.fit_score === null) return byNewest(a, b)
        if (a.fit_score === null) return 1
        if (b.fit_score === null) return -1
        const cmp = b.fit_score - a.fit_score
        return cmp !== 0 ? cmp : byNewest(a, b)
      }
    }
  })
}
