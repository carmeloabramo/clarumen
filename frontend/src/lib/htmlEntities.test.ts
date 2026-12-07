import { describe, expect, it } from 'vitest'
import { decodeHtmlEntities } from './htmlEntities'

describe('decodeHtmlEntities', () => {
  it('shows apostrophes and quotes as typed', () => {
    expect(decodeHtmlEntities('I&#x27;ll drop her a line')).toBe("I'll drop her a line")
    expect(decodeHtmlEntities('&quot;hi&quot; &lt;b&gt;')).toBe('"hi" <b>')
  })
  it('decodes &amp; last, so escaped entities stay literal', () => {
    expect(decodeHtmlEntities('&amp;lt;')).toBe('&lt;')
  })
})
