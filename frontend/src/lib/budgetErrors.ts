import i18n from '../i18n'
import { formatDate } from './formatDate'

/**
 * Translated text for a 429 `budget_exceeded` (backend `BudgetExceeded`).
 * The backend message is an English fallback; the person sees this instead,
 * keyed on which limit was reached. No amounts, ever: Clarumen talks about an
 * allowance, never a price meter (docs/31-unit-economics.md).
 */
export function budgetMessage(scope: unknown, renewsAt?: unknown): string {
  if (scope === 'allowance') {
    const date = typeof renewsAt === 'string' ? formatDate(renewsAt, { day: 'numeric', month: 'long' }) : ''
    return date
      ? i18n.t('budget.allowance', { date })
      : i18n.t('budget.allowanceNoDate')
  }
  if (scope === 'global') return i18n.t('budget.platform')
  return i18n.t('budget.daily')
}

type BudgetDetail = { code?: unknown; scope?: unknown; renews_at?: unknown }

/** The translated message when `detail` is a budget refusal, else null. */
export function budgetMessageFromDetail(detail: unknown): string | null {
  const d = detail as BudgetDetail | undefined
  if (!d || typeof d !== 'object' || d.code !== 'budget_exceeded') return null
  return budgetMessage(d.scope, d.renews_at)
}
