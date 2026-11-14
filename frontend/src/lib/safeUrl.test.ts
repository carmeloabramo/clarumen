import { describe, expect, it } from 'vitest'
import { safeHttpUrl, safeLinkOrPath } from './safeUrl'

const hostile = [
  'javascript:alert(1)',
  'JaVaScRiPt:alert(1)',
  ' javascript:alert(1)',
  'data:text/html,<script>alert(1)</script>',
  'vbscript:msgbox(1)',
  '//evil.example/x',
  'https://ok.example/" onclick="x',
]

describe('safeHttpUrl', () => {
  it('keeps http(s) URLs', () => {
    expect(safeHttpUrl('https://jobs.example.com/r/1?a=b#c')).toBe('https://jobs.example.com/r/1?a=b#c')
    expect(safeHttpUrl('http://example.com')).toBe('http://example.com')
  })
  it.each(hostile)('drops %s', (v) => {
    expect(safeHttpUrl(v)).toBeNull()
  })
  it('drops empty and same-site paths', () => {
    expect(safeHttpUrl('')).toBeNull()
    expect(safeHttpUrl(null)).toBeNull()
    expect(safeHttpUrl('/board')).toBeNull()
  })
})

describe('safeLinkOrPath', () => {
  it('keeps same-site paths and http(s) URLs', () => {
    expect(safeLinkOrPath('/jobs/1?tab=cv')).toBe('/jobs/1?tab=cv')
    expect(safeLinkOrPath('https://example.com/x')).toBe('https://example.com/x')
  })
  it.each(hostile)('drops %s', (v) => {
    expect(safeLinkOrPath(v)).toBeNull()
  })
})
