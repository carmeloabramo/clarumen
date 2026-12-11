import { describe, expect, it } from 'vitest'
import { safeHttpUrl, safeLinkOrPath, sameHost } from './safeUrl'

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

describe('sameHost', () => {
  it('accepts the host the consent screen showed', () => {
    expect(sameHost('https://claude.ai/api/mcp/auth_callback?code=x', 'claude.ai')).toBe(true)
    expect(sameHost('http://[::1]:8080/cb?code=x', '::1')).toBe(true)
  })

  it('refuses a URL the browser reads as another host', () => {
    expect(sameHost('https://evil.example\\@claude.ai/cb?code=x', 'claude.ai')).toBe(false)
    expect(sameHost('https://evil.example/@claude.ai/cb', 'claude.ai')).toBe(false)
    expect(sameHost('https://claude.ai/cb', undefined)).toBe(false)
    expect(sameHost('not a url', 'claude.ai')).toBe(false)
  })
})
