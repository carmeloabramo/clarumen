import type { NavigateFunction } from 'react-router-dom'
import { api } from '../api'
import i18n from '../i18n'
import type { JobDetail } from '../types'

/**
 * "Talk it through with Coach" — opens a role_fit session seeded from the
 * assessment and navigates to /role-fit. Lifted out of AssessmentView on
 * 2026-09-06 so the four-block read's decision bar (AssessmentRead) and the
 * full report share one implementation.
 */
export function buildRoleFitFocusNotes(job: JobDetail): string {
  const a = job.assessment_json
  if (!a) return ''
  const topGaps = a.gaps
    .filter((g) => g.severity === 'blocker' || g.severity === 'soft')
    .slice(0, 3)
    .map((g) => `- ${g.requirement} (${g.severity}): ${g.what_is_missing}`)
    .join('\n')
  const roleLabel = [job.title, job.company].filter(Boolean).join(' at ')
  // Labels follow the UI language so the coach (which mirrors the user's
  // language) doesn't answer an Italian user in English. Data values stay as
  // the assessment wrote them.
  const t = i18n.t.bind(i18n)
  return [
    t('roleFit.opener.role', { role: roleLabel }),
    t('roleFit.opener.assessment', {
      recommendation: a.overall.apply_recommendation.toUpperCase(),
      tier: a.overall.tier,
      score: a.overall.fit_score,
    }),
    topGaps ? `${t('roleFit.opener.topGaps')}\n${topGaps}` : null,
    t('roleFit.opener.energy', { energy: (a.energy_alignment ?? '').slice(0, 200) }),
    t('roleFit.opener.ask'),
  ]
    .filter(Boolean)
    .join('\n')
}

export async function openRoleFitSession(job: JobDetail, nav: NavigateFunction): Promise<void> {
  const a = job.assessment_json
  if (!a) return
  const roleLabel = [job.title, job.company].filter(Boolean).join(' at ')
  type CreatedSession = { id: string }
  const session = await api.post<CreatedSession>('/coach/sessions', {
    context: 'role_fit',
    focus_notes: buildRoleFitFocusNotes(job),
  })
  nav('/role-fit', {
    state: {
      sessionId: session.id,
      jobId: job.id,
      roleLabel,
      recommendation: a.overall.apply_recommendation,
    },
  })
}
