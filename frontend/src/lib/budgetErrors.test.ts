import { describe, expect, it } from 'vitest'
import i18n from '../i18n'
import { budgetMessage, budgetMessageFromDetail } from './budgetErrors'

describe('budgetMessage', () => {
  it('names the renewal date for the allowance and shows no amounts', async () => {
    await i18n.changeLanguage('en')
    const m = budgetMessage('allowance', '2027-01-14T10:00:00+00:00')
    expect(m).toContain('14 January')
    expect(m).not.toMatch(/\$|€/)
  })

  it('falls back to undated text without a renewal date', async () => {
    await i18n.changeLanguage('en')
    expect(budgetMessage('allowance')).toBe(i18n.t('budget.allowanceNoDate'))
  })

  it('maps the daily and platform limits', async () => {
    await i18n.changeLanguage('en')
    expect(budgetMessage('account')).toBe(i18n.t('budget.daily'))
    expect(budgetMessage('global')).toBe(i18n.t('budget.platform'))
  })

  it('ignores details that are not budget refusals', () => {
    expect(budgetMessageFromDetail({ code: 'quota_exceeded' })).toBeNull()
    expect(budgetMessageFromDetail(undefined)).toBeNull()
    expect(budgetMessageFromDetail({ code: 'budget_exceeded', scope: 'account' })).toBe(i18n.t('budget.daily'))
  })
})
