import { describe, expect, it } from 'vitest'
import { captureKind } from './CoachCaptureBody'

const ZERO = '00000000-0000-0000-0000-000000000000'

describe('captureKind', () => {
  it('maps each capture proposal to its card', () => {
    expect(captureKind({ target_table: 'jobs', field: 'job', target_id: ZERO })).toBe('job')
    expect(captureKind({ target_table: 'jobs', field: 'outcome', target_id: 'j1' })).toBe('outcome')
    expect(captureKind({ target_table: 'credentials', field: 'credential', target_id: ZERO })).toBe('credential')
    expect(captureKind({ target_table: 'external_test_results', field: 'test_result', target_id: ZERO })).toBe('testResult')
    expect(captureKind({ target_table: 'user_notes', field: 'note', target_id: ZERO })).toBe('note')
    expect(captureKind({ target_table: 'user_notes', field: 'note', target_id: 'j1' })).toBe('jobNote')
  })

  it('leaves the strategy-library proposals alone', () => {
    expect(captureKind({ target_table: 'career_roles', field: 'summary_bullets', target_id: 'r' })).toBeNull()
    expect(captureKind({ target_table: 'master_cvs', field: 'configuration', target_id: 'c' })).toBeNull()
  })
})
