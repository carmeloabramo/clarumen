/** Authenticated account — replaces the former Profile type (Phase 1.8 collapse).
 * One account = one user = one career direction. */
export type Account = {
  id: string
  email: string
  name: string
  is_admin: boolean
  subscription_status: 'active' | 'inactive'
  intent_path: 'optimizer' | 'searcher' | ''
  interface_language: string
  cv_language: string
}

/** Subset returned by GET /auth/me — auth identity + language prefs only.
 * Used by the module-scoped cache in `hooks/useAccount.ts` so TailoringView /
 * CoverLetterView read `cv_language` without pulling the full account row. */
export type AccountSummary = Pick<
  Account,
  'id' | 'email' | 'name' | 'interface_language' | 'cv_language'
>

export type CVSlot = 'slot_1' | 'slot_2' | 'slot_3'

export const CV_SLOTS: readonly CVSlot[] = ['slot_1', 'slot_2', 'slot_3'] as const

export type MasterCV = {
  id: string
  variant: CVSlot
  title: string
  content_md: string
  role_ids: string[]
  achievement_ids_by_role: Record<string, string[]>
  target_audience: string | null
  positioning_override: string | null
  is_stale: boolean
  is_linkedin_primary: boolean
}

export type CareerBase = { content_md: string }

export type Achievements = { content_md: string }

export type Positioning = { content_md: string }

export type LinkedIn = { content_md: string }

/** GROW stage the LLM tagged each assistant turn with (migration 0063 +
 * agent `parse_stage_sentinel`). `other` covers crisis-handoff,
 * scope-refusal, factual-deferral, and CV-honesty reframe turns —
 * i.e. any turn that is not a GROW-stage move. The stage strip greys
 * all four chips on `other` or null. */
export type CoachStage = 'goal' | 'reality' | 'options' | 'will' | 'other'

/** Returns the GROW stage of the most recent assistant message in a
 * thread, or `null` when no assistant turn exists yet OR the latest
 * assistant turn predates migration 0063 (no `stage` key). The stage
 * strip uses the same null-vs-defined distinction the backend
 * `CoachSession.current_stage` property uses. */
export function lastAssistantStage(
  messages: ReadonlyArray<{ role: string; stage?: CoachStage | null }>,
): CoachStage | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i]
    if (m.role === 'assistant') return m.stage ?? null
  }
  return null
}

export type CoachSynthesis = {
  directions?: Array<{ slot?: string; title?: string; rationale?: string; cv_md?: string }>
  achievements_md?: string
  positioning_md?: string
}

export type LatestSynthesisResponse = {
  session_id: string
  synthesis_kind: string
  synthesis: CoachSynthesis
  closed_at: string | null
}

export type TestKind = 'big5' | 'riasec' | 'schwartz' | 'wlcs'

export type PersonalityResult = {
  test_kind: TestKind
  scores: Record<string, number>
  taken_at: string
}

export type JobStatus = 'to_assess' | 'applied' | 'interview' | 'offer' | 'rejected'

export type AssessmentStatus = 'idle' | 'pending' | 'running' | 'succeeded' | 'failed'

export type Job = {
  id: string
  title: string
  company: string
  location: string
  source_url: string
  status: JobStatus
  comp_min: number | null
  comp_max: number | null
  currency: string | null
  fit_score: number | null
  tier: 'A' | 'B' | 'C' | null
  cv_variant_used: string | null
  energy_rating: number | null
  notes: string
  created_at: string
  applied_at: string | null
  assessment_status: AssessmentStatus
  assessment_at: string | null
  assessment_error: string | null
}

export type JobDetail = Job & {
  raw_text: string
  normalized_json: Record<string, unknown> | null
  assessment_json: AssessmentResult | null
  assessment_md: string
  tailored_cv_md: string
  tailored_cv_pdf_path: string | null
  tailored_cv_docx_path: string | null
  interview_prep_md: string
  cover_letter_md: string | null
  cover_letter_pdf_path: string | null
  cover_letter_docx_path: string | null
  detected_language: string | null
}

export type AssessmentEvidence = {
  source: string
  quote: string
  talking_point: string
}

export type AssessmentMatch = {
  requirement: string
  strength: 'strong' | 'moderate' | 'weak'
  evidence: AssessmentEvidence[]
}

export type AssessmentGap = {
  requirement: string
  severity: 'blocker' | 'soft' | 'nice_to_have'
  what_is_missing: string
  mitigation: string
}

export type AssessmentResult = {
  overall: {
    fit_score: number
    tier: 'A' | 'B' | 'C'
    recommended_cv_slot: CVSlot
    apply_recommendation: 'apply' | 'skip' | 'stretch'
    rationale: string
  }
  matches: AssessmentMatch[]
  gaps: AssessmentGap[]
  hidden_signals: string[]
  energy_alignment: 'high' | 'medium' | 'low'
}
