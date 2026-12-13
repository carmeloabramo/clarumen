/** Authenticated account — replaces the former Profile type (Phase 1.8 collapse).
 * One account = one user = one career direction. */
export type Account = {
  id: string
  email: string
  name: string
  first_name: string | null
  last_name: string | null
  phone: string | null
  location: string | null
  linkedin_url: string | null
  website: string | null
  is_admin: boolean
  /** Set by an admin; unlocks the Clients (/practice) surface. */
  is_practitioner: boolean
  /** True inside a fenced sample-account (demo) session. */
  is_demo: boolean
  subscription_status: 'active' | 'inactive'
  plan_tier?: 'free' | 'pro_monthly' | 'pro_quarterly' | 'pro_annual'
  intent_path: 'optimizer' | 'searcher' | ''
  interface_language: string
  cv_language: string
  // GDPR Art. 9(2)(a) explicit consent for mood-tracking (migration 0186,
  // docs/18-dpia-draft.md risk 2). Gates whether MoodCheckIn can submit.
  mood_tracking_consent: boolean
  // GDPR Art. 9(2)(a) explicit consent for the coach (migration 0200,
  // docs/18-dpia-draft.md risks 2b + 2c). Covers BOTH the distress
  // classifier and the stored transcript. Gates the coach write paths;
  // reads stay open so withdrawal never removes access to your own history.
  coach_consent: boolean
  // Cross-tab learning switch (migration 0226): other tabs feed the profile.
  profile_learning: boolean
}

/** Subset returned by GET /auth/me — auth identity + language prefs only.
 * Used by the module-scoped cache in `hooks/useAccount.ts` so TailoringView /
 * CoverLetterView read `cv_language` without pulling the full account row. */
export type AccountSummary = Pick<
  Account,
  'id' | 'email' | 'name' | 'interface_language' | 'cv_language' | 'coach_consent'
>

export type Education = {
  id: string
  institution: string
  degree: string | null
  field_of_study: string | null
  start_date: string | null
  end_date: string | null
  location: string | null
  grade: string | null
  notes: string | null
}

export type Volunteering = {
  id: string
  organization: string
  role: string | null
  start_date: string | null
  end_date: string | null
  location: string | null
  description: string | null
}

export type Publication = {
  id: string
  title: string
  authors: string | null
  venue: string | null
  year: number | null
  url: string | null
  notes: string | null
}

export type PatentStatus = 'pending' | 'granted'

export type Patent = {
  id: string
  title: string
  inventors: string | null
  patent_number: string | null
  status: PatentStatus
  filing_date: string | null
  grant_date: string | null
  url: string | null
  notes: string | null
}

export type CredentialKind = 'certification' | 'course'

export type Credential = {
  id: string
  kind: CredentialKind
  name: string
  issuer: string | null
  issue_date: string | null
  expiry_date: string | null
  credential_id: string | null
  url: string | null
}

export type Interest = {
  id: string
  text: string
}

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
  // When the slot's content was last composed (LLM compose or coach
  // save-to-library). null = never composed.
  composed_at: string | null
  // Provenance of the recompose config (migration 0138): set by the coach
  // save-to-library endpoint, cleared when the user saves a manual config.
  config_source: 'coach' | 'coach_fallback' | null
}

export type CareerBase = { content_md: string }

export type Achievements = { content_md: string }

export type Positioning = { content_md: string }

export type LinkedIn = { content_md: string }

/** GROW stage the LLM tagged each assistant turn with (migration 0063 +
 * agent `parse_stage_sentinel`). `other` covers crisis-handoff,
 * scope-refusal, factual-deferral, and CV-honesty reframe turns —
 * i.e. any turn that is not a GROW-stage move. The stage strip greys
 * all four chips on `other` or null. The `lastAssistantStage()`
 * helper lives in `lib/coachStage.ts` to keep this module types-only. */
export type CoachStage = 'goal' | 'reality' | 'options' | 'will' | 'other'

export type CoachSynthesis = {
  directions?: Array<{ slot?: string; title?: string; rationale?: string; cv_md?: string }>
  achievements_md?: string
  positioning_md?: string
}

// Mirrors SynthesisKind in backend api/coach.py (Batch 6 P2) — the four
// shipped synthesis vocabularies. The backend serializer fails loudly on
// anything else, so this union is exact, not aspirational.
export type SynthesisKind = 'directions' | 'offer_decision' | 'promotion' | 'negotiation' | 'role_fit'

export type LatestSynthesisResponse = {
  session_id: string
  synthesis_kind: SynthesisKind
  synthesis: CoachSynthesis
  closed_at: string | null
}

/** List item from GET /coach/sessions (P1 session history). Mirrors
 * CoachSessionSummaryOut in backend api/coach.py — a projection of the
 * full session without `messages`/`synthesis`, plus a derived
 * `has_synthesis` flag. */
export type CoachSessionSummary = {
  id: string
  title: string | null
  context: string
  synthesis_kind: SynthesisKind | null
  has_synthesis: boolean
  status: string
  created_at: string
  updated_at: string
}

// Battery v2 (2026-06-06): schwartz/wlcs removed entirely (licensing;
// stored rows dropped in migration 0145).
export type TestKind = 'big5' | 'riasec' | 'wip' | 'work_agency'

export type PersonalityResult = {
  test_kind: TestKind
  scores: Record<string, number>
  taken_at: string
}

export type JobStatus = 'to_assess' | 'applied' | 'interview' | 'offer' | 'rejected'

/** Outcome record (migration 0201, plan Step 1). Who decided, on a job in a
 * terminal column. Pairing rules mirror backend/app/services/job_outcomes.py
 * in src/lib/outcomes.ts — keep the three in step. */
export type OutcomeReason =
  | 'passed'
  | 'withdrew'
  | 'no_reply'
  | 'after_cv'
  | 'after_interview'
  | 'accepted'
  | 'declined'
export type PassDriver = 'fit' | 'compensation' | 'location' | 'energy' | 'timing' | 'other'

/** Coach memory (GET /coach/memory?context=…), entry-based since migration 0193;
 * per-entry pin / edit / forget since plan Step 2 (2026-09-06). */
export type CoachMemorySource = { id: string; title: string | null; closed_at: string | null }
export type CoachMemoryEntry = {
  id: string
  text: string
  pinned: boolean
  updated_at: string
  source_session_count: number
  source_sessions: CoachMemorySource[]
}
export type CoachMemory = {
  digest_md: string
  entries: CoachMemoryEntry[]
  updated_at: string
  source_session_count: number
  context: string
}

/** A coach commitment (coach_commitments), as returned by GET /coach/commitments. */
export type CoachCommitment = {
  id: string
  context: string
  next_step: string
  due: string | null
  obstacle: string | null
  accountability: string | null
  status: 'open' | 'superseded' | 'reviewed'
  review_kind: 'done' | 'partial' | 'dropped' | null
  review_note: string | null
  created_at: string
  resolved_at: string | null
}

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
  // Bucket B B24 — derived 0-100 score from assessment_json.
  // See backend/app/services/match_score.py for the formula. null when
  // the assessment hasn't run yet or the payload is malformed.
  match_score: number | null
  cv_variant_used: string | null
  energy_rating: number | null
  notes: string
  created_at: string
  applied_at: string | null
  assessment_status: AssessmentStatus
  assessment_at: string | null
  assessment_error: string | null
  rejected_at: string | null
  outcome_reason: OutcomeReason | null
  pass_driver: PassDriver | null
  outcome_note: string | null
  outcome_recorded_at: string | null
}

export type RolePlacementValue = 'main' | 'other' | 'exclude'

/** A single career role returned by GET /career-base/roles. */
export type CareerRole = {
  id: string
  company: string
  title: string
  start_date: string | null
  end_date: string | null
}

/** Claim provenance (migration 0202, plan Step 3): the verifier's read of
 * the tailored CV. `summary.unsourced` counts high/medium-confidence
 * unsourced bullets only. */
export type ProvenanceBullet = {
  text: string
  role_heading: string
  source_kind: 'achievement' | 'role' | null
  source_id: string | null
  confidence: 'high' | 'medium' | 'low'
  overreach: boolean
  note: string
}
export type CvProvenance = {
  checked_at: string
  source_md_sha256: string
  bullets: ProvenanceBullet[]
  summary: { bullets: number; sourced: number; unsourced: number; overreach: number; unchecked?: boolean }
}

export type JobDetail = Job & {
  raw_text: string
  normalized_json: Record<string, unknown> | null
  assessment_json: AssessmentResult | null
  assessment_md: string
  tailored_cv_md: string
  tailored_cv_pdf_path: string | null
  tailored_cv_docx_path: string | null
  tailored_cv_pages: number | null
  interview_prep_md: string
  cover_letter_md: string | null
  cover_letter_pdf_path: string | null
  cover_letter_docx_path: string | null
  detected_language: string | null
  // 1-based position among pending queue rows; null unless
  // assessment_status === 'pending' (Stage 0.5 expected-wait affordance)
  queue_position: number | null
  // Per-role placement overrides for tailoring. Absent id = Auto.
  // null means not set; otherwise a map of role_id → placement.
  role_placements: Record<string, RolePlacementValue> | null
  cv_provenance: CvProvenance | null
  cv_provenance_stale: boolean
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
    // null when the account has zero composed CVs at assessment time —
    // there is no slot to recommend.
    recommended_cv_slot: CVSlot | null
    apply_recommendation: 'apply' | 'skip' | 'stretch'
    // BLUF verdict shown beside the score (assessor v4+). Optional:
    // assessments persisted before v4 won't carry it.
    headline?: string
    rationale: string
  }
  matches: AssessmentMatch[]
  gaps: AssessmentGap[]
  hidden_signals: string[]
  energy_alignment: 'high' | 'medium' | 'low'
}

// --- Coach–client link (PR B1). The human coach is a guest in the client's
// workspace; the client controls the three share scopes. Named "practice" in
// code to stay clear of the AI Coach feature. ---

export type ShareScope = 'share_profile' | 'share_strategy' | 'share_search'

export type ShareFlags = Record<ShareScope, boolean>

/** Client-side view of a link (GET /accounts/me/coaches). */
export type CoachLink = ShareFlags & {
  id: string
  coach_name: string
  coach_email: string
  status: 'invited' | 'active'
  note: string | null
  invited_at: string
  responded_at: string | null
}

/** Coach-side view of a link (GET /practice/clients). */
export type ClientLink = ShareFlags & {
  id: string
  client_email: string
  client_name: string | null
  status: 'invited' | 'active' | 'declined' | 'revoked'
  invited_at: string
  responded_at: string | null
  last_viewed_at: string | null
}

// --- Coach's view of one client (PR B2). Everything is read-only. A scope the
// client has not shared arrives as `null` in the brief and as a 404 on its
// detail endpoint; the UI renders that as "not shared", never as empty. ---

export type BriefJob = {
  id: string
  title: string
  company: string
  outcome_reason?: OutcomeReason | null
}

export type BriefStage = 'unknown' | 'starting' | 'profile' | 'strategy' | 'search'

export type ClientBrief = {
  /** What "new / changed" is measured from; null = never reviewed. */
  since: string | null
  stage: BriefStage
  profile: null | {
    has_career_base: boolean
    career_base_updated_at: string | null
    career_base_changed: boolean
    roles: number
    achievements: number
    achievements_without_metric: number
    new_achievements: string[]
    new_achievements_count: number
  }
  strategy: null | {
    has_positioning: boolean
    positioning_updated_at: string | null
    positioning_changed: boolean
    has_career_brief: boolean
    career_brief_composed_at: string | null
    career_brief_changed: boolean
    master_cvs: { variant: string; title: string; updated_at: string | null; changed: boolean }[]
  }
  search: null | {
    total: number
    by_status: Record<JobStatus, number>
    in_interview: BriefJob[]
    open_offers: BriefJob[]
    applied_since: BriefJob[]
    applied_since_count: number
    outcomes_since: BriefJob[]
    outcomes_since_count: number
  }
  /** The coach's own next-step actions. Always present, not tied to a share scope. */
  actions: {
    open: number
    overdue: number
    done_since: string[]
    done_since_count: number
    dropped_since: string[]
    dropped_since_count: number
  }
}

/** A next step a human coach set for a client (coach's view). */
export type CoachAction = {
  id: string
  text: string
  /** Bare date, YYYY-MM-DD. */
  due_date: string | null
  status: 'open' | 'done' | 'dropped'
  client_note: string | null
  created_at: string
  resolved_at: string | null
}

/** An open action as the client sees it. */
export type MyCoachAction = {
  id: string
  coach_name: string
  text: string
  due_date: string | null
  created_at: string
}

export type ClientOverview = { client: ClientLink; brief: ClientBrief }

export type SharedRole = {
  id: string
  company: string
  title: string
  start_date: string | null
  end_date: string | null
  location: string | null
  summary: string | null
  summary_bullets: string[]
}

export type SharedAchievement = {
  id: string
  role_id: string | null
  title: string
  context: string | null
  metric: string | null
  skills: string[]
}

export type SharedProfile = {
  career_base_md: string
  career_base_updated_at: string | null
  roles: SharedRole[]
  achievements: SharedAchievement[]
}

export type SharedMasterCv = {
  variant: string
  title: string
  content_md: string
  updated_at: string | null
}

export type SharedStrategy = {
  positioning_md: string
  positioning_updated_at: string | null
  career_brief_md: string
  career_brief_composed_at: string | null
  master_cvs: SharedMasterCv[]
}

export type SharedJob = {
  id: string
  title: string
  company: string
  location: string | null
  status: JobStatus
  applied_at: string | null
  outcome_reason: OutcomeReason | null
  pass_driver: PassDriver | null
  outcome_recorded_at: string | null
  has_tailored_cv: boolean
  has_cover_letter: boolean
  created_at: string
  updated_at: string
}

export type SharedJobDetail = {
  job: SharedJob
  tailored_cv_md: string
  cover_letter_md: string
}

/** Preferences layer (migration 0227). Only `confirmed` rows reach the AI
 * features; `suggested` ones come from the nightly pass and wait for the user. */
export interface ProfilePreferenceEvidence {
  kind: string
  id: string | null
  label: string
  date: string | null
}

export interface ProfilePreference {
  id: string
  text: string
  status: 'suggested' | 'confirmed' | 'dismissed'
  origin: 'user' | 'nightly' | 'coach' | 'mcp'
  evidence: ProfilePreferenceEvidence[]
  rationale: string | null
  created_at: string
  resolved_at: string | null
}

