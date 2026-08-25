import { describe, expect, it } from 'vitest'

import { hasMarkdownHeadings } from './cv'

describe('hasMarkdownHeadings', () => {
  it('is false for nullish and empty input', () => {
    expect(hasMarkdownHeadings(null)).toBe(false)
    expect(hasMarkdownHeadings(undefined)).toBe(false)
    expect(hasMarkdownHeadings('')).toBe(false)
  })

  it('detects a heading on the first line', () => {
    expect(hasMarkdownHeadings('# Jane Doe')).toBe(true)
  })

  it('detects a heading further down the document', () => {
    // The `m` flag is what makes this work — without it, only a heading at
    // position 0 would match, and every legacy flat CV with a leading
    // paragraph would be misread as structured.
    expect(hasMarkdownHeadings('Some intro prose\n\n## Experience\n')).toBe(true)
  })

  it('accepts every ATX level from h1 to h6', () => {
    for (let level = 1; level <= 6; level++) {
      expect(hasMarkdownHeadings(`${'#'.repeat(level)} Heading`)).toBe(true)
    }
  })

  it('is false for a flat CV with no headings at all', () => {
    // This is the case the function exists to find: content from the
    // pre-v6 cv_composer prompt, which CvPreview has no structure to style.
    expect(hasMarkdownHeadings('Jane Doe\nEngineer\n\nAcme, 2020-2024')).toBe(false)
  })

  it('requires whitespace after the hashes', () => {
    // `#hashtag` is not a heading. Neither is a bare rule of hashes.
    expect(hasMarkdownHeadings('#hashtag')).toBe(false)
    expect(hasMarkdownHeadings('###')).toBe(false)
  })

  it('is false for more than six hashes', () => {
    expect(hasMarkdownHeadings('####### Too deep')).toBe(false)
  })
})
