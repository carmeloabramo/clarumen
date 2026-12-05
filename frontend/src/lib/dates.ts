import { uiLocale } from '@/lib/formatDate'

// Month-precision date helpers — the canonical pattern for CV-adjacent
// dates per docs/04-frontend.md. Moved out of BackgroundSections.tsx in
// the Batch 6 cleanup so other components can import instead of copying.

// CVs use month+year precision. The native <input type="month"> emits "YYYY-MM";
// our Date columns store a full day, so we normalize to the 1st of the month on
// save and slice back to "YYYY-MM" on load.
// Guard the slice: only a well-formed "YYYY-MM…" string yields a month value;
// anything shorter/malformed renders the input blank rather than garbage.
export const isoToMonth = (iso: string | null): string =>
  iso && iso.length >= 7 ? iso.slice(0, 7) : ''
export const monthToIso = (m: string): string | null => (m.trim() ? `${m.trim()}-01` : null)

// Localized "Sep 2020" label. Build the Date from numeric parts — NOT
// new Date("2020-09-01"), which parses as UTC midnight and can shift back a day
// in negative-offset timezones.
// `locale` is optional: pass the active i18n language so the label follows the
// app language rather than the browser's.
export function fmtMonth(iso: string | null, locale?: string): string {
  if (!iso) return ''
  const [y, m] = iso.split('-')
  if (!y || !m) return ''
  return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString(uiLocale(locale), {
    year: 'numeric',
    month: 'short',
  })
}

// Localized day label ("14 Nov 2026"). Accepts a full timestamp or a bare
// "YYYY-MM-DD"; the latter is built from numeric parts for the same
// UTC-shift reason as fmtMonth. Unparseable input yields ''.
export function fmtDate(iso: string | null | undefined, locale?: string): string {
  if (!iso) return ''
  const bare = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
  const d = bare ? new Date(Number(bare[1]), Number(bare[2]) - 1, Number(bare[3])) : new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString(uiLocale(locale), { year: 'numeric', month: 'short', day: 'numeric' })
}
