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
export function fmtMonth(iso: string | null): string {
  if (!iso) return ''
  const [y, m] = iso.split('-')
  if (!y || !m) return ''
  return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
  })
}
