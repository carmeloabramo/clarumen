export type Profile = {
  id: string
  name: string
  avatar: string
  has_api_key: boolean
  llm_provider: string
  llm_model: string
  intent_path: 'optimizer' | 'searcher' | ''
}

export const PROVIDERS: Record<string, { label: string; models: string[] }> = {
  anthropic: {
    label: 'Anthropic',
    models: ['claude-opus-4-7', 'claude-sonnet-4-6', 'claude-haiku-4-5-20251001'],
  },
  openai: {
    label: 'OpenAI',
    models: ['gpt-4o', 'gpt-4o-mini'],
  },
}

export const MODEL_LABELS: Record<string, string> = {
  'claude-opus-4-7': 'Claude Opus 4.7',
  'claude-sonnet-4-6': 'Claude Sonnet 4.6',
  'claude-haiku-4-5-20251001': 'Claude Haiku 4.5',
  'gpt-4o': 'GPT-4o',
  'gpt-4o-mini': 'GPT-4o mini',
}

export type CVSlot = 'slot_1' | 'slot_2' | 'slot_3'

export const CV_SLOTS: readonly CVSlot[] = ['slot_1', 'slot_2', 'slot_3'] as const

export type MasterCV = {
  id: string
  variant: CVSlot
  title: string
  content_md: string
}

export type CareerBase = { content_md: string }

export type Achievements = { content_md: string }

export type Positioning = { content_md: string }

export type LinkedIn = { content_md: string }

export type TestKind = 'big5' | 'riasec'

export type PersonalityResult = {
  test_kind: TestKind
  scores: Record<string, number>
  taken_at: string
}

export type Prompt = {
  kind: 'normalize_ad' | 'assessment' | 'tailoring' | 'interview_prep'
  content: string
}

export type JobStatus = 'to_assess' | 'applied' | 'interview' | 'offer' | 'rejected'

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
}

export type JobDetail = Job & {
  raw_text: string
  normalized_json: Record<string, unknown> | null
  assessment_json: AssessmentResult | null
  assessment_md: string
  tailored_cv_md: string
  tailored_cv_pdf_path: string | null
  interview_prep_md: string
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
