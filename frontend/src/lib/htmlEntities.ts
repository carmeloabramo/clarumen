/** Reverses Python's `html.escape` (the five entities it writes) for display.
 * Moderation excerpts are stored escaped at write time on purpose; React
 * escapes again on render, so decoding here is safe and shows "I'll" rather
 * than "I&#x27;ll". `&amp;` goes last so "&amp;lt;" stays "&lt;". */
export function decodeHtmlEntities(s: string): string {
  return s
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/g, "'")
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, '&')
}
