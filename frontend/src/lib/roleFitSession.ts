import type { NavigateFunction } from 'react-router-dom'
import { api } from '../api'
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
  return [
    `Role: ${roleLabel}`,
    `Assessment: ${a.overall.apply_recommendation.toUpperCase()} · Tier ${a.overall.tier} · Fit score ${a.overall.fit_score}/10`,
    topGaps ? `Top gaps:\n${topGaps}` : null,
    `Energy alignment: ${(a.energy_alignment ?? '').slice(0, 200)}`,
    `Help me think through whether I should actually pursue this role.`,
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
