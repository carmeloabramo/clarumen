import { describe, expect, it } from 'vitest'

import type { CoachStage } from '../types'
import { lastAssistantStage } from './coachStage'

type Msg = { role: string; stage?: CoachStage | null }

describe('lastAssistantStage', () => {
  it('is null for an empty thread', () => {
    expect(lastAssistantStage([])).toBeNull()
  })

  it('is null when the user has spoken but the coach has not', () => {
    expect(lastAssistantStage([{ role: 'user' }])).toBeNull()
  })

  it('returns the stage of the assistant turn', () => {
    const messages: Msg[] = [{ role: 'user' }, { role: 'assistant', stage: 'goal' }]
    expect(lastAssistantStage(messages)).toBe('goal')
  })

  it('returns the LAST assistant turn, not the first', () => {
    // The scan runs backwards for exactly this reason: the strip must track
    // where the conversation is now, not where it started.
    const messages: Msg[] = [
      { role: 'assistant', stage: 'goal' },
      { role: 'user' },
      { role: 'assistant', stage: 'reality' },
      { role: 'user' },
      { role: 'assistant', stage: 'options' },
    ]
    expect(lastAssistantStage(messages)).toBe('options')
  })

  it('ignores user turns that sit after the last assistant turn', () => {
    const messages: Msg[] = [{ role: 'assistant', stage: 'will' }, { role: 'user' }]
    expect(lastAssistantStage(messages)).toBe('will')
  })

  it('is null when the latest assistant turn predates migration 0063', () => {
    // Pre-0063 rows carry no `stage` key at all. `?? null` must convert that
    // to null rather than letting undefined reach the strip — and it must be
    // read off the LATEST turn even when an older one does have a stage.
    const messages: Msg[] = [
      { role: 'assistant', stage: 'goal' },
      { role: 'assistant' },
    ]
    expect(lastAssistantStage(messages)).toBeNull()
  })

  it('treats an explicit null stage the same as a missing one', () => {
    expect(lastAssistantStage([{ role: 'assistant', stage: null }])).toBeNull()
  })
})
