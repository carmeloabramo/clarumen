import { describe, expect, it } from 'vitest'

import { fmtDate, fmtMonth, isoToMonth, monthToIso } from './dates'

describe('the suite runs in a negative-offset timezone', () => {
  it('is west of UTC, or the fmtMonth test below proves nothing', () => {
    // getTimezoneOffset() is minutes BEHIND UTC, so positive means west.
    // This guard exists because the timezone test is vacuous in UTC and in
    // all of CET/EU — it would pass just as happily against the buggy
    // implementation it is meant to catch. If someone drops the `env.TZ` pin
    // from vitest.config.ts, this fails loudly instead of the suite quietly
    // going green for the wrong reason.
    expect(new Date().getTimezoneOffset()).toBeGreaterThan(0)
  })
})

describe('isoToMonth', () => {
  it('slices a full ISO date down to YYYY-MM', () => {
    expect(isoToMonth('2020-09-01')).toBe('2020-09')
    expect(isoToMonth('2020-09-01T00:00:00Z')).toBe('2020-09')
  })

  it('accepts a string that is already month-precision', () => {
    expect(isoToMonth('2020-09')).toBe('2020-09')
  })

  it('returns empty for null', () => {
    expect(isoToMonth(null)).toBe('')
  })

  it('returns empty for anything too short to hold a month', () => {
    // The guard is deliberate: <input type="month"> renders blank on '',
    // whereas a truncated slice would render garbage.
    expect(isoToMonth('')).toBe('')
    expect(isoToMonth('2020')).toBe('')
    expect(isoToMonth('2020-9')).toBe('')
  })
})

describe('monthToIso', () => {
  it('normalizes a month to the first of that month', () => {
    expect(monthToIso('2020-09')).toBe('2020-09-01')
  })

  it('trims surrounding whitespace before building the date', () => {
    expect(monthToIso('  2020-09  ')).toBe('2020-09-01')
  })

  it('returns null for empty and whitespace-only input', () => {
    // null, not '' — the column is nullable and an empty string would fail
    // the backend's date parsing rather than clearing the field.
    expect(monthToIso('')).toBeNull()
    expect(monthToIso('   ')).toBeNull()
  })

  it('round-trips with isoToMonth', () => {
    expect(isoToMonth(monthToIso('2020-09'))).toBe('2020-09')
  })
})

describe('fmtMonth', () => {
  it('does NOT shift back a year in a negative-offset timezone', () => {
    // The bug this function was written to avoid: new Date("2020-01-01")
    // parses as UTC midnight, which is 2019-12-31 19:00 in New York — so a
    // naive implementation renders "Dec 2019" for a January start date.
    // Building from numeric parts keeps it local. Asserting on the YEAR keeps
    // this locale-independent across the EN/IT/ES/FR UI languages.
    const formatted = fmtMonth('2020-01-01')
    expect(formatted).toContain('2020')
    expect(formatted).not.toContain('2019')
  })

  it('does not shift back a month mid-year either', () => {
    expect(fmtMonth('2020-09-01')).not.toContain('Aug')
  })

  it('returns empty for null', () => {
    expect(fmtMonth(null)).toBe('')
  })

  it('returns empty for malformed input rather than "Invalid Date"', () => {
    expect(fmtMonth('')).toBe('')
    expect(fmtMonth('2020')).toBe('')
  })
})

describe('fmtDate', () => {
  it('formats a bare date from numeric parts, in the given locale', () => {
    expect(fmtDate('2026-11-14', 'en')).toBe('Nov 14, 2026')
    expect(fmtDate('2026-11-14', 'fr')).toBe('14 nov. 2026')
  })
  it('accepts a full timestamp', () => {
    expect(fmtDate('2026-11-14T12:00:00Z', 'en')).toBe('Nov 14, 2026')
  })
  it('returns empty for missing or unparseable input', () => {
    expect(fmtDate(null)).toBe('')
    expect(fmtDate('not a date')).toBe('')
  })
})
