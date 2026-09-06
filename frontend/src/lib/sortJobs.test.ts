import { describe, expect, it } from 'vitest'

import type { Job } from '../types'
import { DEFAULT_SORT, isSortOption, SORT_OPTIONS, sortJobs } from './sortJobs'

/**
 * Minimal Job fixture. `sortJobs` reads exactly three fields — title,
 * fit_score, created_at — so the rest is filler that only exists to satisfy
 * the type. Kept as a factory so each case names only what it varies.
 */
function job(overrides: Partial<Job> & { id: string }): Job {
  return {
    title: 'Engineer',
    company: 'Acme',
    location: 'Remote',
    source_url: '',
    status: 'saved' as Job['status'],
    comp_min: null,
    comp_max: null,
    currency: null,
    fit_score: null,
    tier: null,
    match_score: null,
    cv_variant_used: null,
    energy_rating: null,
    notes: '',
    created_at: '2026-01-01T00:00:00Z',
    applied_at: null,
    assessment_status: 'none' as Job['assessment_status'],
    assessment_at: null,
    assessment_error: null,
    rejected_at: null,
    outcome_reason: null,
    pass_driver: null,
    outcome_note: null,
    outcome_recorded_at: null,
    ...overrides,
  }
}

const ids = (jobs: Job[]) => jobs.map((j) => j.id)

describe('isSortOption', () => {
  it('accepts every declared option', () => {
    for (const opt of SORT_OPTIONS) expect(isSortOption(opt)).toBe(true)
  })

  it('rejects null and unknown values', () => {
    // The guard exists because the value arrives from localStorage, where a
    // stale key from a removed sort option would otherwise reach the switch.
    expect(isSortOption(null)).toBe(false)
    expect(isSortOption('')).toBe(false)
    expect(isSortOption('fit_asc')).toBe(false)
    expect(isSortOption('date_desc ')).toBe(false)
  })

  it('has date_desc as the default', () => {
    expect(isSortOption(DEFAULT_SORT)).toBe(true)
    expect(DEFAULT_SORT).toBe('date_desc')
  })
})

describe('sortJobs — never mutates', () => {
  it('returns a new array and leaves the input order untouched', () => {
    // The docstring calls this out explicitly because `jobs` is React state:
    // an in-place sort would mutate state and skip a re-render.
    const input = [
      job({ id: 'old', created_at: '2020-01-01T00:00:00Z' }),
      job({ id: 'new', created_at: '2026-01-01T00:00:00Z' }),
    ]
    const before = ids(input)

    const result = sortJobs(input, 'date_desc')

    expect(result).not.toBe(input)
    expect(ids(input)).toEqual(before)
    expect(ids(result)).toEqual(['new', 'old'])
  })

  it('handles an empty list', () => {
    expect(sortJobs([], 'fit_desc')).toEqual([])
  })
})

describe('sortJobs — date_desc', () => {
  it('orders newest first', () => {
    const jobs = [
      job({ id: 'mid', created_at: '2023-06-01T00:00:00Z' }),
      job({ id: 'oldest', created_at: '2020-01-01T00:00:00Z' }),
      job({ id: 'newest', created_at: '2026-08-01T00:00:00Z' }),
    ]
    expect(ids(sortJobs(jobs, 'date_desc'))).toEqual(['newest', 'mid', 'oldest'])
  })
})

describe('sortJobs — fit_desc', () => {
  it('orders by descending fit score', () => {
    const jobs = [
      job({ id: 'low', fit_score: 20 }),
      job({ id: 'high', fit_score: 90 }),
      job({ id: 'mid', fit_score: 55 }),
    ]
    expect(ids(sortJobs(jobs, 'fit_desc'))).toEqual(['high', 'mid', 'low'])
  })

  it('sinks nulls to the bottom, below even the lowest score', () => {
    // The invariant the comment states: an unassessed job is "unknown", not
    // "low fit". A null must never interleave with scored cards.
    //
    // Asserted as a PARTITION rather than an exact sequence, and over an
    // interleaved input of nine. A three-element version of this test passed
    // against a deliberately broken comparator during mutation testing
    // (2026-08-25): inverting the null branch yields an inconsistent
    // comparator, and for small inputs V8's comparison order happens to
    // return the right answer anyway. Size and shape are load-bearing here.
    const jobs = [
      job({ id: 'n1', fit_score: null }),
      job({ id: 's50', fit_score: 50 }),
      job({ id: 'n2', fit_score: null }),
      job({ id: 's1', fit_score: 1 }),
      job({ id: 'n3', fit_score: null }),
      job({ id: 's99', fit_score: 99 }),
      job({ id: 'n4', fit_score: null }),
      job({ id: 's70', fit_score: 70 }),
      job({ id: 'n5', fit_score: null }),
    ]

    const result = ids(sortJobs(jobs, 'fit_desc'))
    const lastScored = Math.max(...result.map((id, i) => (id.startsWith('s') ? i : -1)))
    const firstNull = Math.min(
      ...result.map((id, i) => (id.startsWith('n') ? i : Number.MAX_SAFE_INTEGER)),
    )

    expect(lastScored).toBeLessThan(firstNull)
    expect(result.slice(0, 4)).toEqual(['s99', 's70', 's50', 's1'])
    expect(result.slice(4).sort()).toEqual(['n1', 'n2', 'n3', 'n4', 'n5'])
  })

  it('sinks a trailing null even when a scored job precedes it', () => {
    // Exercises the `b.fit_score === null` branch specifically — the mirror
    // of the case above, where the null is the second argument.
    const jobs = [
      job({ id: 'a', fit_score: 50 }),
      job({ id: 'null-first', fit_score: null }),
      job({ id: 'b', fit_score: 60 }),
      job({ id: 'null-last', fit_score: null }),
    ]
    const result = ids(sortJobs(jobs, 'fit_desc'))
    expect(result.slice(0, 2)).toEqual(['b', 'a'])
    expect(result.slice(2)).toEqual(['null-first', 'null-last'])
  })

  it('breaks equal scores by newest first', () => {
    const jobs = [
      job({ id: 'tied-old', fit_score: 70, created_at: '2020-01-01T00:00:00Z' }),
      job({ id: 'tied-new', fit_score: 70, created_at: '2026-01-01T00:00:00Z' }),
    ]
    expect(ids(sortJobs(jobs, 'fit_desc'))).toEqual(['tied-new', 'tied-old'])
  })

  it('breaks an all-null group by newest first rather than leaving it arbitrary', () => {
    // Without this branch the null group would keep input order, and cards
    // would jitter between renders as the array is rebuilt.
    const jobs = [
      job({ id: 'old', fit_score: null, created_at: '2020-01-01T00:00:00Z' }),
      job({ id: 'new', fit_score: null, created_at: '2026-01-01T00:00:00Z' }),
    ]
    expect(ids(sortJobs(jobs, 'fit_desc'))).toEqual(['new', 'old'])
  })
})

describe('sortJobs — title_asc', () => {
  it('orders alphabetically', () => {
    const jobs = [
      job({ id: 'c', title: 'Carpenter' }),
      job({ id: 'a', title: 'Analyst' }),
      job({ id: 'b', title: 'Builder' }),
    ]
    expect(ids(sortJobs(jobs, 'title_asc'))).toEqual(['a', 'b', 'c'])
  })

  it('treats titles differing only by accent or case as EQUAL, falling through to the tiebreak', () => {
    // This is the real content of `sensitivity: 'base'`. Titles whose base
    // letters match must compare equal, so ordering falls through to the
    // stable newest-first tiebreak rather than being decided by an accent or
    // a capital — which is what keeps the order identical across the
    // EN/IT/ES/FR locales.
    //
    // Written this way after mutation testing (2026-08-25): an earlier
    // version asserted the relative order of "Ingénieur" and "ingenieur
    // logiciel", which survives sensitivity: 'variant' unchanged, because a
    // primary-level prefix difference dominates either way. Base-EQUAL
    // strings are the only input that distinguishes the two settings.
    // The accented title is deliberately the NEWER one. Under 'base' the two
    // compare equal, so the newest-first tiebreak puts it first. Under
    // 'variant' the accent is a real difference that sorts it AFTER the plain
    // title, ignoring the dates entirely — so the two settings disagree here
    // and this test can tell them apart. (With the dates the other way round
    // both settings return the same order and the test proves nothing.)
    const jobs = [
      job({ id: 'old-plain', title: 'resume analyst', created_at: '2020-01-01T00:00:00Z' }),
      job({ id: 'new-accented', title: 'Résumé Analyst', created_at: '2026-01-01T00:00:00Z' }),
    ]
    expect(ids(sortJobs(jobs, 'title_asc'))).toEqual(['new-accented', 'old-plain'])
  })

  it('still orders base-different titles normally around the accented ones', () => {
    const jobs = [
      job({ id: 'z', title: 'Zoologist' }),
      job({ id: 'accented', title: 'Ingénieur' }),
      job({ id: 'a', title: 'Analyst' }),
    ]
    expect(ids(sortJobs(jobs, 'title_asc'))).toEqual(['a', 'accented', 'z'])
  })

  it('breaks identical titles by newest first', () => {
    const jobs = [
      job({ id: 'old', title: 'Engineer', created_at: '2020-01-01T00:00:00Z' }),
      job({ id: 'new', title: 'Engineer', created_at: '2026-01-01T00:00:00Z' }),
    ]
    expect(ids(sortJobs(jobs, 'title_asc'))).toEqual(['new', 'old'])
  })

  it('treats a missing title as empty rather than throwing', () => {
    // `a.title ?? ''` — the type says string, but the null-coalesce is there
    // because the API has shipped nulls here before.
    const jobs = [
      job({ id: 'titled', title: 'Analyst' }),
      job({ id: 'untitled', title: null as unknown as string }),
    ]
    expect(ids(sortJobs(jobs, 'title_asc'))).toEqual(['untitled', 'titled'])
  })
})
