import i18n from '@/i18n'

/**
 * Locale-aware date helpers. Bare `toLocaleDateString()` follows the browser
 * locale (US month-first for most EN browsers); an EU product wants the UI
 * language to decide, with English mapped to en-GB (day-month-year, 24h).
 */
export function uiLocale(lang?: string): string {
  const l = lang || i18n.language || 'en'
  return l === 'en' ? 'en-GB' : l
}

type DateInput = string | number | Date

function toDate(input: DateInput): Date | null {
  const d = input instanceof Date ? input : new Date(input)
  return Number.isNaN(d.getTime()) ? null : d
}

/** "14 May 2026" by default; pass Intl options to override. Invalid -> ''. */
export function formatDate(
  input: DateInput,
  opts: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' },
  lang?: string,
): string {
  const d = toDate(input)
  return d ? d.toLocaleDateString(uiLocale(lang), opts) : ''
}

/** "14 May 2026, 11:47:07" by default; pass Intl options to override. */
export function formatDateTime(
  input: DateInput,
  opts: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' },
  lang?: string,
): string {
  const d = toDate(input)
  return d ? d.toLocaleString(uiLocale(lang), opts) : ''
}
