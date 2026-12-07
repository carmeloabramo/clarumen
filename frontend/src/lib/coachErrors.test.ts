import { describe, expect, it } from 'vitest'
import i18n from '../i18n'
import { ApiError } from '../api'
import { coachErrorFromStream, offTopicError, parseCoachError } from './coachErrors'

describe('offTopicError', () => {
  it('turns app_help into a help card, not a refusal', () => {
    expect(offTopicError('app_help').kind).toBe('app_help')
  })

  it('uses the translated refusal for every other reason', () => {
    for (const reason of ['code_request', 'jailbreak_attempt', undefined]) {
      const e = offTopicError(reason)
      expect(e.kind).toBe('off_topic')
      expect(e.message).not.toBe('')
    }
    expect(offTopicError('meta_question').message).not.toBe(offTopicError('code_request').message)
  })
})

describe('parseCoachError off_topic', () => {
  it('ignores a server message and reads the reason', () => {
    const err = new ApiError(422, 'x', { code: 'off_topic', reason: 'app_help', message: 'English only' })
    expect(parseCoachError(err).kind).toBe('app_help')
  })

  it('handles the stream shape too', () => {
    expect(coachErrorFromStream({ code: 'off_topic', message: '' }).kind).toBe('off_topic')
  })
})

describe('coachErrorFromStream budget refusals (0283)', () => {
  it('names the allowance and its renewal date, not the daily limit', async () => {
    await i18n.changeLanguage('en')
    const e = coachErrorFromStream({
      code: 'budget_exceeded', message: 'English fallback',
      scope: 'allowance', renews_at: '2027-01-14T10:00:00+00:00',
    })
    expect(e.kind).toBe('budget_exceeded')
    expect(e.message).toContain('14 January')
    expect(e.message).not.toContain('English fallback')
  })
})
