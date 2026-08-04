import i18n from '../i18n'

/**
 * Compact relative timestamp ("just now" / "5m ago" / "3h ago" / "2d ago").
 * Extracted from CareerCoach.tsx (P1) when the session-history surfaces
 * needed the same formatting. Lives outside React, so it uses the
 * module-level `i18n` import rather than useTranslation(). Safe because
 * i18n.init() resolves synchronously with bundled resources (see
 * i18n/index.ts). Keys: careerCoach.relativeTime.* (all four locales).
 */
export function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 2) return i18n.t('careerCoach.relativeTime.justNow')
  if (mins < 60) return i18n.t('careerCoach.relativeTime.minutesAgo', { count: mins })
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return i18n.t('careerCoach.relativeTime.hoursAgo', { count: hrs })
  return i18n.t('careerCoach.relativeTime.daysAgo', { count: Math.floor(hrs / 24) })
}
