import { ApiError } from '../api'
import type {
  BriefStage,
  ClientLink,
  CoachAction,
  CoachLink,
  JobStatus,
  SharedAchievement,
  SharedJob,
  SharedRole,
  ShareFlags,
  ShareScope,
} from '../types'

/** Scope order is the order the UI always shows them in. */
export const SHARE_SCOPES: readonly ShareScope[] = [
  'share_profile',
  'share_strategy',
  'share_search',
] as const

export const NO_SHARING: ShareFlags = {
  share_profile: false,
  share_strategy: false,
  share_search: false,
}

/** Which scopes a link currently shares, in display order. */
export function sharedScopes(link: ShareFlags): ShareScope[] {
  return SHARE_SCOPES.filter((s) => link[s])
}

export function sharesNothing(link: ShareFlags): boolean {
  return sharedScopes(link).length === 0
}

/** Invitations awaiting the client's response. */
export function pendingInvites(links: CoachLink[]): CoachLink[] {
  return links.filter((l) => l.status === 'invited')
}

/** Coach list: live relationships first (active, then invited), then history,
 * each group newest invitation first. Never mutates. */
const STATUS_ORDER: Record<ClientLink['status'], number> = {
  active: 0,
  invited: 1,
  declined: 2,
  revoked: 3,
}
export function sortClients(clients: ClientLink[]): ClientLink[] {
  return [...clients].sort(
    (a, b) =>
      STATUS_ORDER[a.status] - STATUS_ORDER[b.status] ||
      b.invited_at.localeCompare(a.invited_at),
  )
}

export type InviteErrorKind =
  | 'already_linked'
  | 'declined'
  | 'self_invite'
  | 'invalid_email'
  | 'rate_limited'
  | 'unknown'

/** Classify a POST /practice/invites failure so the dialog can show a
 * specific message. 409s carry `detail.code`; 422 = bad email; 429 = limit. */
export function inviteErrorKind(e: unknown): InviteErrorKind {
  if (!(e instanceof ApiError)) return 'unknown'
  if (e.status === 409) {
    const code = (e.detail as { code?: unknown } | undefined)?.code
    if (code === 'already_linked' || code === 'declined' || code === 'self_invite') return code
    return 'unknown'
  }
  if (e.status === 422) return 'invalid_email'
  if (e.status === 429) return 'rate_limited'
  return 'unknown'
}

export function looksLikeEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim())
}

// --- Coach's view of one client (PR B2) ---

/** Scope -> the brief / detail section it gates. */
export const SCOPE_TAB = {
  share_profile: 'profile',
  share_strategy: 'strategy',
  share_search: 'search',
} as const satisfies Record<ShareScope, string>

export type ClientTab = (typeof SCOPE_TAB)[ShareScope]

const STAGES: ReadonlySet<string> = new Set<BriefStage>([
  'unknown',
  'starting',
  'profile',
  'strategy',
  'search',
])

/** The API's stage, narrowed. A value this build doesn't know (a newer
 * backend) degrades to `unknown` instead of an untranslated blank. */
export function normalizeStage(stage: string | null | undefined): BriefStage {
  return stage && STAGES.has(stage) ? (stage as BriefStage) : 'unknown'
}

/** True for the 404 a coach gets when a link is no longer active or the scope
 * is not (any longer) shared. */
export function isNotShared(e: unknown): boolean {
  return e instanceof ApiError && e.status === 404
}

/** "+N more" count for a capped title list: the API returns the first few
 * titles plus the true total. Never negative. */
export function moreCount(shown: number, total: number): number {
  return Math.max(0, total - shown)
}

/** Active work first, closed last. Within a status the most recently touched
 * job leads. Never mutates. */
const JOB_STATUS_ORDER: Record<JobStatus, number> = {
  interview: 0,
  offer: 1,
  applied: 2,
  to_assess: 3,
  rejected: 4,
}
export function sortSharedJobs(jobs: SharedJob[]): SharedJob[] {
  return [...jobs].sort(
    (a, b) =>
      (JOB_STATUS_ORDER[a.status] ?? 99) - (JOB_STATUS_ORDER[b.status] ?? 99) ||
      b.updated_at.localeCompare(a.updated_at),
  )
}

export function hasDocuments(job: Pick<SharedJob, 'has_tailored_cv' | 'has_cover_letter'>): boolean {
  return job.has_tailored_cv || job.has_cover_letter
}

export type RoleGroup = { role: SharedRole; achievements: SharedAchievement[] }

/** Achievements grouped under the role they belong to (newest role first).
 * Achievements with no role, or pointing at a role that isn't in the list,
 * land in `unassigned` so nothing the client shared disappears. */
export function groupAchievementsByRole(
  roles: SharedRole[],
  achievements: SharedAchievement[],
): { groups: RoleGroup[]; unassigned: SharedAchievement[] } {
  const ids = new Set(roles.map((r) => r.id))
  const groups = [...roles]
    .sort((a, b) => (b.start_date ?? '').localeCompare(a.start_date ?? ''))
    .map((role) => ({ role, achievements: achievements.filter((a) => a.role_id === role.id) }))
  const unassigned = achievements.filter((a) => !a.role_id || !ids.has(a.role_id))
  return { groups, unassigned }
}

/** First word of a client's name, for sentences like "Anna hasn't shared…".
 * Null when there is no usable name (the caller falls back to "Your client"). */
export function firstName(name: string | null | undefined): string | null {
  const first = name?.trim().split(/\s+/)[0]
  return first || null
}

// --- Coach-set actions (PR B3) ---

export const MAX_OPEN_ACTIONS = 5
export const ACTION_TEXT_MAX = 300

/** Local calendar date as YYYY-MM-DD (not UTC: "today" is the user's today). */
export function localToday(now: Date = new Date()): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`
}

/** True when a bare YYYY-MM-DD due date is strictly before today in local
 * time. Due today is not overdue. Null / malformed -> false. */
export function isOverdue(due: string | null | undefined, now: Date = new Date()): boolean {
  if (!due || !/^\d{4}-\d{2}-\d{2}$/.test(due)) return false
  return due < localToday(now)
}

export type ActionErrorKind =
  | 'rejected'
  | 'empty'
  | 'too_many'
  | 'resolved'
  | 'rate_limited'
  | 'gone'
  | 'unknown'

/** Classify a coach-action failure so each code gets its own message. */
export function actionErrorKind(e: unknown): ActionErrorKind {
  if (!(e instanceof ApiError)) return 'unknown'
  const code = (e.detail as { code?: unknown } | undefined)?.code
  if (e.status === 422) return code === 'action_rejected' ? 'rejected' : code === 'empty_action' ? 'empty' : 'unknown'
  if (e.status === 409) return code === 'too_many_actions' ? 'too_many' : code === 'action_resolved' ? 'resolved' : 'unknown'
  if (e.status === 429) return 'rate_limited'
  if (e.status === 404) return 'gone'
  return 'unknown'
}

/** Open first (newest first), then answered by most recently answered.
 * The API already orders them; this keeps the UI correct regardless. Never mutates. */
export function splitActions(actions: CoachAction[]): { open: CoachAction[]; answered: CoachAction[] } {
  const open = actions
    .filter((a) => a.status === 'open')
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
  const answered = actions
    .filter((a) => a.status !== 'open')
    .sort((a, b) => (b.resolved_at ?? b.created_at).localeCompare(a.resolved_at ?? a.created_at))
  return { open, answered }
}
