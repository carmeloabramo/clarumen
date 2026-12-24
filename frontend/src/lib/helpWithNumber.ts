import type { TFunction } from 'i18next'

/** The achievement a "Help me work it out" button was pressed on. */
export type AchievementForCoach = {
  title: string
  roleTitle?: string
  company?: string
}

/** Router state for /career-base: open the coach on this achievement. */
export type CareerBaseLocationState = { helpWithNumber?: AchievementForCoach }

/** The message sent to the coach in the user's name. It names the achievement
 * because the coach sees only what is said in the conversation, not which
 * button was pressed. */
export function helpWithNumberMessage(t: TFunction, a: AchievementForCoach): string {
  return a.roleTitle && a.company
    ? t('floatingCoach.messageHelpWithNumberRole', {
        title: a.title, role: a.roleTitle, company: a.company,
      })
    : t('floatingCoach.messageHelpWithNumber', { title: a.title })
}
