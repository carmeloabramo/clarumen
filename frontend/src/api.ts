import { budgetMessageFromDetail } from './lib/budgetErrors'

/** API base prefix. Exported so consumers that bypass the `api.*` helpers
 * (raw `fetch` for SSE streaming, anchor-tag downloads for the artefact
 * endpoints) prepend the same prefix and stay consistent.
 *
 * Cloud migration: the SPA (clarumen.com, Cloudflare Pages) and the API
 * (api.clarumen.com, Render) are different origins, so a production build
 * sets VITE_API_BASE=https://api.clarumen.com/api. Left unset in local dev,
 * it falls back to the same-origin '/api' the Vite proxy forwards to :8000. */
export const BASE = import.meta.env.VITE_API_BASE ?? '/api'

export class ApiError extends Error {
  status: number
  // Structured payload from FastAPI's `detail` when it's an object,
  // otherwise undefined. Use this for code-based error handling.
  detail: unknown
  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.status = status
    this.detail = detail
  }
}

async function request<T>(path: string, init?: RequestInit, jsonBody = true): Promise<T> {
  const baseHeaders: HeadersInit = jsonBody ? { 'Content-Type': 'application/json' } : {}
  const res = await fetch(BASE + path, {
    // 'include' (not 'same-origin'): in production the SPA and API are
    // different origins (clarumen.com → api.clarumen.com), so the session
    // cookie only rides cross-origin requests with credentials included.
    // Same-site (shared clarumen.com registrable domain) + SameSite=lax
    // means the cookie is still sent; 'include' is a no-op in same-origin dev.
    credentials: 'include',
    headers: {
      ...baseHeaders,
      ...(init?.headers ?? {}),
    },
    ...init,
  })
  if (!res.ok) {
    let message = `HTTP ${res.status}`
    let detail: unknown = undefined
    try {
      const body = await res.json()
      if (body?.detail !== undefined) {
        if (typeof body.detail === 'string') {
          message = body.detail
        } else if (typeof body.detail === 'object' && body.detail !== null) {
          detail = body.detail
          if (typeof (body.detail as { message?: unknown }).message === 'string') {
            message = (body.detail as { message: string }).message
          }
        }
      }
    } catch { /* ignore */ }
    // Budget refusals carry a code; show translated text, not the backend's
    // English fallback (0283).
    if (res.status === 429) message = budgetMessageFromDetail(detail) ?? message
    throw new ApiError(res.status, message, detail)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(p: string) => request<T>(p),
  post: <T>(p: string, body?: unknown) =>
    request<T>(p, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  put: <T>(p: string, body?: unknown) =>
    request<T>(p, { method: 'PUT', body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(p: string, body?: unknown) =>
    request<T>(p, { method: 'PATCH', body: body ? JSON.stringify(body) : undefined }),
  delete: <T>(p: string) => request<T>(p, { method: 'DELETE' }),
  // Upload helper for multipart/form-data endpoints. Skips the auto-injected
  // application/json Content-Type so the browser can set the multipart
  // boundary itself. Same error envelope, same credentials, same BASE prefix.
  upload: <T>(p: string, form: FormData) =>
    request<T>(p, { method: 'POST', body: form }, false),
}

// --- Invite-code API helpers ---

export type InviteCodeOut = {
  id: string
  label: string
  max_uses: number
  uses: number
  grants_full_access: boolean
  expires_at: string | null
  revoked_at: string | null
  created_at: string
}

export type InviteListResponse = {
  invites_required: boolean
  /** 0 = no cap. */
  signup_cap: number
  /** Verified, non-demo accounts: what counts against the cap. */
  signed_up: number
  codes: InviteCodeOut[]
}

export type MintInviteResponse = {
  invite: InviteCodeOut
  code: string
  signup_url: string
}

export const inviteApi = {
  list: () => api.get<InviteListResponse>('/admin/invites'),
  updateSettings: (invites_required: boolean, signup_cap?: number) =>
    api.put<InviteListResponse>(
      '/admin/invites/settings',
      signup_cap === undefined ? { invites_required } : { invites_required, signup_cap },
    ),
  mint: (body: {
    label: string
    max_uses?: number
    expires_at?: string | null
    grants_full_access?: boolean
  }) =>
    api.post<MintInviteResponse>('/admin/invites', body),
  revoke: (id: string) => api.post<void>(`/admin/invites/${id}/revoke`),
}

// --- Segment-lead ("request access") API helpers ---

export type LeadSegment = 'coach' | 'company' | 'contact' | 'waitlist'

export type RequestAccessPayload = {
  // Required for every segment except 'waitlist' (email-only homepage form) —
  // the backend model validator enforces this; see api/leads.py.
  name?: string
  email: string
  segment: LeadSegment
  message?: string
  source_page?: string
  // Honeypot — real users leave it empty; bots that auto-fill every field
  // get silently dropped server-side. Always sent (usually "").
  company_website?: string
  // UI language, so the acknowledgement email comes back in the language the
  // person was reading. They are unauthenticated, so there is no account row
  // to read it from. Only acted on for segment='contact'.
  language?: string
}

export type AccessRequestOut = {
  id: string
  name: string | null
  email: string
  segment: LeadSegment
  message: string | null
  source_page: string | null
  created_at: string
}

export type CheckoutPlan = 'pro_monthly' | 'pro_quarterly'

export const billingApi = {
  // Returns a Stripe Checkout URL for the caller to navigate to. JSON rather
  // than a 307 because Checkout URLs are single-use and a redirect response is
  // the kind of thing an intermediary might cache.
  // `immediatePerformanceRequested` is the consumer's Art. 8(8) express request
  // that we begin supplying during the 14-day withdrawal period. Passed
  // explicitly with no default so a caller cannot start a checkout without it —
  // the backend 422s if it is false or missing. Without it Art. 14(4)(a) means a
  // withdrawing customer owes nothing at all, however much they used.
  // See docs/24-legal-research.md §1.
  checkout: (plan: CheckoutPlan, immediatePerformanceRequested: boolean) =>
    api.post<{ url: string }>('/billing/checkout', {
      plan,
      immediate_performance_requested: immediatePerformanceRequested,
    }),
  // Stripe Customer Portal — cancel, change card, download invoices. Not a
  // nicety: Dutch consumer law requires cancellation to be available the same
  // way the customer signed up, and sign-up here is online.
  portal: () => api.post<{ url: string }>('/billing/portal', {}),
  // art. 6:230oa BW requires a clearly visible, ALWAYS-AVAILABLE withdrawal
  // function during the period. Fetched on its own rather than read off a
  // cached /accounts/me payload — a stale cache is exactly how a control that
  // must always be available silently stops being available.
  withdrawalEligibility: () => api.get<WithdrawalEligibility>('/billing/withdrawal'),
  withdraw: (body: { consumer_name: string; confirm_email: string; confirmed: boolean }) =>
    api.post<{ ok: true; submitted_at: string }>('/billing/withdraw', body),
}

export type WithdrawalEligibility = {
  open: boolean
  deadline?: string | null
  plan_tier?: string | null
  contract_started_at?: string | null
  suggested_name?: string | null
  suggested_email?: string | null
}

export const leadApi = {
  requestAccess: (body: RequestAccessPayload) =>
    api.post<{ ok: true }>('/leads/request-access', body),
  list: (segment?: LeadSegment) =>
    api.get<AccessRequestOut[]>(`/admin/leads${segment ? `?segment=${segment}` : ''}`),
}

// --- Jobs: status + outcome record (plan Step 1, 2026-09-06) ---

import type { CoachAction, MyCoachAction, ClientLink, ClientOverview, SharedJob, SharedJobDetail, SharedProfile, SharedStrategy, CoachCommitment, CoachLink, ShareFlags, CoachMemoryEntry, ProfilePreference, CvProvenance, Job, JobStatus, OutcomeReason, PassDriver } from './types'

export type StatusBody = {
  status: JobStatus
  outcome_reason?: OutcomeReason
  pass_driver?: PassDriver | null
  outcome_note?: string | null
}

export type OutcomeBody = {
  outcome_reason: OutcomeReason
  pass_driver?: PassDriver | null
  outcome_note?: string | null
}

export const jobsApi = {
  /** Move a card; optionally record the outcome in the same call. */
  setStatus: (id: string, body: StatusBody) => api.patch<Job>(`/jobs/${id}/status`, body),
  /** Record or edit an outcome on a job already in Closed / Offer (409 otherwise). */
  setOutcome: (id: string, body: OutcomeBody) => api.patch<Job>(`/jobs/${id}/outcome`, body),
  /** Claim provenance: a second pass over the current tailored CV (409 without one). */
  checkProvenance: (id: string, trigger: 'tailor' | 'condense' | 'manual' = 'manual') =>
    api.post<CvProvenance>(`/jobs/${id}/cv/provenance`, { trigger }),
  /** "Not now" on a Home next step: hides it for a while; a status change clears it. */
  snoozeNextStep: (id: string, kind: 'interview_prep' | 'follow_up' | 'decide') =>
    api.post<void>(`/jobs/${id}/next-step/snooze`, { kind }),
}

export const coachApi = {
  listCommitments: (status: 'open' | 'superseded' | 'reviewed' = 'open') =>
    api.get<CoachCommitment[]>(`/coach/commitments?status=${status}`),
  reviewCommitment: (id: string, body: { kind: 'done' | 'partial' | 'dropped'; note?: string | null }) =>
    api.post<CoachCommitment>(`/coach/commitments/${id}/review`, body),
  // Memory UX (plan Step 2): a text edit auto-pins server-side; 422 when the
  // layer is full (the message names the fix: shorten or forget another).
  updateMemoryEntry: (id: string, body: { text?: string; pinned?: boolean }) =>
    api.patch<CoachMemoryEntry>(`/coach/memory/entries/${id}`, body),
  forgetMemoryEntry: (id: string) => api.delete<void>(`/coach/memory/entries/${id}`),
  addMemoryEntry: (context: string, text: string) =>
    api.post<CoachMemoryEntry>('/coach/memory/entries', { context, text }),
}

// --- Preferences layer (migration 0227): GET lists confirmed then suggested;
// POST adds a confirmed one; PATCH edits (and confirms a suggestion). ---

export const profileApi = {
  listPreferences: () => api.get<ProfilePreference[]>('/profile/preferences'),
  addPreference: (text: string) => api.post<ProfilePreference>('/profile/preferences', { text }),
  editPreference: (id: string, text: string) =>
    api.patch<ProfilePreference>(`/profile/preferences/${id}`, { text }),
  confirmPreference: (id: string) =>
    api.post<ProfilePreference>(`/profile/preferences/${id}/confirm`),
  dismissPreference: (id: string) =>
    api.post<ProfilePreference>(`/profile/preferences/${id}/dismiss`),
  deletePreference: (id: string) => api.delete<void>(`/profile/preferences/${id}`),
}

// --- Coach–client link (PR B1). Client side = /accounts/me/coaches, coach
// side = /practice/*. Named "practice" to stay clear of the AI Coach. ---

export const coachLinkApi = {
  list: () => api.get<CoachLink[]>('/accounts/me/coaches'),
  accept: (id: string, flags: ShareFlags) =>
    api.post<CoachLink>(`/accounts/me/coaches/${id}/accept`, flags),
  decline: (id: string) => api.post<void>(`/accounts/me/coaches/${id}/decline`),
  update: (id: string, flags: Partial<ShareFlags>) =>
    api.patch<CoachLink>(`/accounts/me/coaches/${id}`, flags),
  stopSharing: (id: string) => api.delete<void>(`/accounts/me/coaches/${id}`),
  // PR B3: next steps a coach set for this client (open ones only).
  actions: () => api.get<MyCoachAction[]>('/accounts/me/coach-actions'),
  resolveAction: (id: string, body: { status: 'done' | 'dropped'; note?: string }) =>
    api.post<void>(`/accounts/me/coach-actions/${id}/resolve`, body),
}

export const practiceApi = {
  clients: () => api.get<ClientLink[]>('/practice/clients'),
  invite: (body: { email: string; note?: string }) =>
    api.post<ClientLink>('/practice/invites', body),
  remove: (id: string) => api.delete<void>(`/practice/clients/${id}`),
  // PR B2: the coach's read-only view of one client. Detail endpoints 404 when
  // the client has not shared that scope (or the link is no longer active).
  overview: (id: string) => api.get<ClientOverview>(`/practice/clients/${id}`),
  markReviewed: (id: string) => api.post<ClientLink>(`/practice/clients/${id}/reviewed`),
  profile: (id: string) => api.get<SharedProfile>(`/practice/clients/${id}/profile`),
  strategy: (id: string) => api.get<SharedStrategy>(`/practice/clients/${id}/strategy`),
  search: (id: string) => api.get<SharedJob[]>(`/practice/clients/${id}/search`),
  job: (id: string, jobId: string) =>
    api.get<SharedJobDetail>(`/practice/clients/${id}/search/${jobId}`),
  // PR B3: coach-set actions. Not scope-gated; 404 = link no longer active.
  actions: (id: string) => api.get<CoachAction[]>(`/practice/clients/${id}/actions`),
  addAction: (id: string, body: { text: string; due_date?: string | null }) =>
    api.post<CoachAction>(`/practice/clients/${id}/actions`, body),
  withdrawAction: (id: string, actionId: string) =>
    api.delete<void>(`/practice/clients/${id}/actions/${actionId}`),
}

// --- Demo mode (sample accounts) ---

export type DemoPerson = {
  account_id: string
  /** Stable role key, e.g. 'coach'. Drives where we land after entering. */
  key: string
  label: string
  current: boolean
}

export type DemoPeople = { people: DemoPerson[] }

export const demoApi = {
  // Admin side
  list: () => api.get<DemoPeople>('/admin/demo'),
  reset: () => api.post<DemoPeople>('/admin/demo/reset'),
  enter: (accountId: string) => api.post<{ ok: true }>(`/admin/demo/enter/${accountId}`),
  // Inside a demo session
  people: () => api.get<DemoPeople>('/auth/demo/people'),
  switchTo: (accountId: string) => api.post<{ ok: true }>(`/auth/demo/switch/${accountId}`),
  exit: () => api.post<{ ok: true; restored: boolean }>('/auth/demo/exit'),
}
