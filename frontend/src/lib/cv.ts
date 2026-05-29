/**
 * True if the Markdown contains at least one ATX heading (`#`..`######`).
 *
 * Used to detect legacy "flat" CVs composed by an older cv_composer prompt
 * (before v6 mandated `#` name / `##` section headings). Such content has no
 * structure for CvPreview to style, so the UI nudges the user to recompose.
 */
export function hasMarkdownHeadings(md: string | null | undefined): boolean {
  if (!md) return false
  return /^#{1,6}\s/m.test(md)
}
