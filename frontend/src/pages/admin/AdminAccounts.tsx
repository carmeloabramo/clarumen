import { Fragment, useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, Trash2, AlertTriangle, ArrowUp, ArrowDown, ArrowUpDown } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api'
import { isReauthRequired } from '@/lib/demo'
import { sortAccounts, type SortKey, type SortDir } from '@/lib/sortAccounts'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDate } from '@/lib/formatDate'

export type AdminAccount = {
  id: string
  email: string
  name: string
  is_admin: boolean
  is_practitioner: boolean
  subscription_status: string
  plan_tier: string
  billing_exempt: boolean
  mcp_access?: boolean
  created_at: string
  llm_calls_30d: number
  llm_cost_cents_30d: number
  jobs_total: number
  last_active_at: string | null
  first_verified_at?: string | null
}

type DeletePreview = {
  account_id: string
  email: string
  jobs: number
  coach_sessions: number
  feedback: number
  llm_calls: number
}

type AgentRow = { agent: string; calls: number; cost_cents: number }

type AccountMetrics = {
  llm: {
    total_calls: number
    total_input_tokens: number
    total_output_tokens: number
    total_cost_cents: number
    success_rate: number
    calls_30d: number
    cost_cents_30d: number
    by_agent: AgentRow[]
    last_call_at: string | null
  }
  jobs: { total: number; applied: number; rejected: number; last_event_at: string | null }
  documents: {
    career_base_updated_at: string | null
    achievements_updated_at: string | null
    positioning_updated_at: string | null
    linkedin_updated_at: string | null
    master_cv_count: number
    master_cv_last_updated_at: string | null
  }
  personality: { kind: string; taken_at: string }[]
}


function relativeTime(iso: string | null): string {
  if (!iso) return 'Never'
  const diff = Date.now() - new Date(iso).getTime()
  const d = Math.floor(diff / 86400000)
  if (d === 0) return 'Today'
  if (d === 1) return 'Yesterday'
  if (d < 30) return `${d}d ago`
  const m = Math.floor(d / 30)
  return `${m}mo ago`
}

function fmtCost(cents: number): string {
  return cents === 0 ? '$0' : `$${(cents / 100).toFixed(2)}`
}

function DocRow({ label, iso }: { label: string; iso: string | null }) {
  return (
    <div className="flex justify-between text-xs py-0.5">
      <span className="text-muted-foreground">{label}</span>
      <span className={iso ? 'text-foreground' : 'text-faint'}>
        {iso ? formatDate(iso) : 'never'}
      </span>
    </div>
  )
}

function MetricsPanel({ accountId }: { accountId: string }) {
  const [data, setData] = useState<AccountMetrics | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get<AccountMetrics>(`/admin/accounts/${accountId}/metrics`)
      .then(setData)
      .catch(() => toast.error('Failed to load metrics'))
      .finally(() => setLoading(false))
  }, [accountId])

  if (loading) {
    return (
      <div className="bg-muted/30 border-b border-border px-4 py-4 grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="space-y-2">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-3/4" />
          <Skeleton className="h-3 w-2/3" />
        </div>
        <div className="space-y-2">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-3/4" />
        </div>
      </div>
    )
  }
  if (!data) return null

  return (
    <div className="bg-muted/30 border-b border-border px-4 py-4 grid grid-cols-1 md:grid-cols-2 gap-6 text-sm">
      <div>
        <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">LLM Usage</div>
        <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs mb-3">
          <span className="text-muted-foreground">All-time calls</span><span className="text-foreground">{data.llm.total_calls}</span>
          <span className="text-muted-foreground">All-time cost</span><span className="text-foreground">{fmtCost(data.llm.total_cost_cents)}</span>
          <span className="text-muted-foreground">Last 30d calls</span><span className="text-foreground">{data.llm.calls_30d}</span>
          <span className="text-muted-foreground">Last 30d cost</span><span className="text-foreground">{fmtCost(data.llm.cost_cents_30d)}</span>
          <span className="text-muted-foreground">Input tokens</span><span className="text-foreground">{data.llm.total_input_tokens.toLocaleString()}</span>
          <span className="text-muted-foreground">Output tokens</span><span className="text-foreground">{data.llm.total_output_tokens.toLocaleString()}</span>
          <span className="text-muted-foreground">Success rate</span><span className="text-foreground">{(data.llm.success_rate * 100).toFixed(0)}%</span>
          <span className="text-muted-foreground">Last call</span><span className="text-foreground">{relativeTime(data.llm.last_call_at)}</span>
        </div>
        {data.llm.by_agent.length > 0 && (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-muted-foreground">
                <th className="text-left font-normal pb-1">Agent</th>
                <th className="text-right font-normal pb-1">Calls</th>
                <th className="text-right font-normal pb-1">Cost</th>
              </tr>
            </thead>
            <tbody>
              {data.llm.by_agent.map((a) => (
                <tr key={a.agent}>
                  <td className="font-mono py-0.5 text-foreground">{a.agent}</td>
                  <td className="text-right py-0.5 text-foreground">{a.calls}</td>
                  <td className="text-right py-0.5 text-foreground">{fmtCost(a.cost_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="space-y-4">
        <div>
          <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">Jobs</div>
          <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
            <span className="text-muted-foreground">Total</span><span className="text-foreground">{data.jobs.total}</span>
            <span className="text-muted-foreground">Applied</span><span className="text-foreground">{data.jobs.applied}</span>
            <span className="text-muted-foreground">Rejected</span><span className="text-foreground">{data.jobs.rejected}</span>
            <span className="text-muted-foreground">Last activity</span><span className="text-foreground">{relativeTime(data.jobs.last_event_at)}</span>
          </div>
        </div>

        <div>
          <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-1">Documents</div>
          <DocRow label="Career base" iso={data.documents.career_base_updated_at} />
          <DocRow label="Achievements" iso={data.documents.achievements_updated_at} />
          <DocRow label="Positioning" iso={data.documents.positioning_updated_at} />
          <DocRow label="LinkedIn" iso={data.documents.linkedin_updated_at} />
          <DocRow label={`CV variants (${data.documents.master_cv_count})`} iso={data.documents.master_cv_last_updated_at} />
        </div>

        <div>
          <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-1">Personality tests</div>
          {data.personality.length === 0
            ? <div className="text-xs text-faint">None completed</div>
            : data.personality.map((t) => (
              <div key={t.kind} className="flex justify-between text-xs py-0.5">
                <span className="text-muted-foreground">{t.kind}</span>
                <span className="text-foreground">{formatDate(t.taken_at)}</span>
              </div>
            ))
          }
        </div>
      </div>
    </div>
  )
}

function SortableHead({
  label,
  sortKey: key,
  currentKey,
  currentDir,
  onSort,
}: {
  label: string
  sortKey: SortKey
  currentKey: SortKey | null
  currentDir: SortDir
  onSort: (key: SortKey) => void
}) {
  const active = currentKey === key
  return (
    <TableHead className="p-0" aria-sort={active ? (currentDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
      <button
        type="button"
        onClick={() => onSort(key)}
        className="flex h-12 w-full items-center gap-1 px-4 text-left font-medium text-muted-foreground hover:text-foreground"
      >
        {label}
        {active ? (
          currentDir === 'asc' ? (
            <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
          )
        ) : (
          <ArrowUpDown className="h-3.5 w-3.5 opacity-40" aria-hidden="true" />
        )}
      </button>
    </TableHead>
  )
}

export default function AdminAccounts() {
  const [accounts, setAccounts] = useState<AdminAccount[]>([])
  const [loading, setLoading] = useState(true)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [deleteTarget, setDeleteTarget] = useState<{ accountId: string; email: string } | null>(null)
  const [preview, setPreview] = useState<DeletePreview | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [confirmText, setConfirmText] = useState('')
  const [sortKey, setSortKey] = useState<SortKey | null>(null)
  const [sortDir, setSortDir] = useState<SortDir>('asc')

  useEffect(() => {
    api.get<AdminAccount[]>('/admin/accounts').then(setAccounts).finally(() => setLoading(false))
  }, [])

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortKey(key)
      setSortDir('asc')
    }
  }

  const sortedAccounts = useMemo(() => sortAccounts(accounts, sortKey, sortDir), [accounts, sortKey, sortDir])

  const patch = async (
    id: string,
    body: Partial<{
      is_admin: boolean
      is_practitioner: boolean
      subscription_status: string
      plan_tier: string
      billing_exempt: boolean
      mcp_access: boolean
    }>,
  ) => {
    try {
      const updated = await api.patch<AdminAccount>(`/admin/accounts/${id}`, body)
      // Merge only the flags this PATCH can change. The PATCH response carries
      // no usage stats, so spreading the whole object reset the row's calls,
      // cost, jobs and last-active to their 0/"Never" defaults until reload.
      const { is_admin, is_practitioner, subscription_status, plan_tier, billing_exempt, mcp_access } = updated
      setAccounts((prev) =>
        prev.map((a) =>
          a.id === id
            ? { ...a, is_admin, is_practitioner, subscription_status, plan_tier, billing_exempt, mcp_access }
            : a,
        ),
      )
      toast.success('Updated')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Update failed')
    }
  }

  const openDelete = async (accountId: string, email: string) => {
    setDeleteTarget({ accountId, email })
    setPreview(null)
    setConfirmText('')
    try {
      const p = await api.get<DeletePreview>(`/admin/accounts/${accountId}/delete-preview`)
      setPreview(p)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Could not load preview')
      setDeleteTarget(null)
    }
  }

  const confirmDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await api.delete(`/admin/accounts/${deleteTarget.accountId}`)
      setAccounts((prev) => prev.filter((a) => a.id !== deleteTarget.accountId))
      setExpanded((prev) => {
        const next = new Set(prev)
        next.delete(deleteTarget.accountId)
        return next
      })
      toast.success(`Deleted ${deleteTarget.email}`)
      setDeleteTarget(null)
    } catch (e) {
      toast.error(
        isReauthRequired(e)
          ? 'For safety, deleting an account needs a sign-in from the last hour. Sign out, sign in again, then retry.'
          : e instanceof Error
            ? e.message
            : 'Delete failed',
      )
    } finally {
      setDeleting(false)
    }
  }

  const toggle = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id); else next.add(id)
      return next
    })
  }

  if (loading) {
    return (
      <div className="space-y-2">
        {[1, 2, 3, 4, 5].map(i => <Skeleton key={i} className="h-12 w-full" />)}
      </div>
    )
  }

  return (
    <>
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="w-6"></TableHead>
          <SortableHead label="Account" sortKey="name" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <SortableHead label="Email" sortKey="email" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <SortableHead label="Created" sortKey="created_at" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <SortableHead label="Calls (30d)" sortKey="llm_calls_30d" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <SortableHead label="Cost (30d)" sortKey="llm_cost_cents_30d" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <SortableHead label="Jobs" sortKey="jobs_total" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <SortableHead label="Last active" sortKey="last_active_at" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <SortableHead label="Standing" sortKey="subscription_status" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <TableHead className="px-4 font-medium text-muted-foreground">Plan</TableHead>
          <TableHead className="px-4 font-medium text-muted-foreground">Comp</TableHead>
          <SortableHead label="Admin" sortKey="is_admin" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
          <TableHead className="px-4 font-medium text-muted-foreground">Coach</TableHead>
          <TableHead className="px-4 font-medium text-muted-foreground">MCP</TableHead>
          <TableHead className="w-12"></TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {sortedAccounts.map((a) => (
          <Fragment key={a.id}>
            <TableRow className="cursor-pointer" onClick={() => toggle(a.id)}>
              <TableCell className="text-muted-foreground">
                {expanded.has(a.id) ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              </TableCell>
              <TableCell>
                {a.name ? (
                  <span className="font-medium text-foreground">{a.name}</span>
                ) : (
                  // No name yet: the app asks for one on their next visit. The
                  // email local part is a stand-in so the row stays readable.
                  <span className="text-muted-foreground italic" title="No name yet. They'll be asked for one on their next visit.">
                    {a.email.split('@')[0]}
                  </span>
                )}
                {!a.first_verified_at && (
                  <span
                    className="ml-2 inline-block rounded border border-border px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-muted-foreground"
                    title="Asked for a sign-in link but never opened it, so they have never been inside the app."
                  >
                    link not opened
                  </span>
                )}
              </TableCell>
              <TableCell className="text-muted-foreground text-xs">{a.email}</TableCell>
              <TableCell className="text-muted-foreground">{formatDate(a.created_at)}</TableCell>
              <TableCell className="text-foreground">{a.llm_calls_30d}</TableCell>
              <TableCell className="text-foreground">{fmtCost(a.llm_cost_cents_30d)}</TableCell>
              <TableCell className="text-foreground">{a.jobs_total}</TableCell>
              <TableCell className="text-muted-foreground">{relativeTime(a.last_active_at)}</TableCell>
              <TableCell onClick={(e) => e.stopPropagation()}>
                <Select
                  value={a.subscription_status}
                  onValueChange={(v) => patch(a.id, { subscription_status: v })}
                >
                  <SelectTrigger className="h-7 w-24 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="active">active</SelectItem>
                    <SelectItem value="inactive">inactive</SelectItem>
                  </SelectContent>
                </Select>
              </TableCell>
              <TableCell onClick={(e) => e.stopPropagation()}>
                {/* Entitlement, orthogonal to standing above. Until a payment
                    provider is wired this is the only way to mark someone paid,
                    which is what makes invoice/bank-transfer revenue possible. */}
                <Select
                  value={a.plan_tier}
                  onValueChange={(v) => patch(a.id, { plan_tier: v })}
                >
                  <SelectTrigger className="h-7 w-32 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="free">free</SelectItem>
                    <SelectItem value="pro_monthly">pro_monthly</SelectItem>
                    <SelectItem value="pro_annual">pro_annual</SelectItem>
                  </SelectContent>
                </Select>
              </TableCell>
              <TableCell onClick={(e) => e.stopPropagation()}>
                {/* Comp access: full entitlements, never billed. Deliberately
                    NOT a plan_tier value — plan_tier becomes Stripe-owned, and
                    a comp account has no subscription to reconcile against, so
                    a 'comp' tier would be silently reset to free. Overrides the
                    Plan column entirely: exempt accounts pass every gate
                    regardless of tier. Audited as billing_exempt_changed. */}
                <input
                  type="checkbox"
                  checked={a.billing_exempt}
                  onChange={(e) => patch(a.id, { billing_exempt: e.target.checked })}
                  className="cursor-pointer accent-primary h-4 w-4"
                  aria-label={`Billing exempt for ${a.email}`}
                />
              </TableCell>
              <TableCell onClick={(e) => e.stopPropagation()}>
                <input
                  type="checkbox"
                  checked={a.is_admin}
                  onChange={(e) => patch(a.id, { is_admin: e.target.checked })}
                  className="cursor-pointer accent-primary h-4 w-4"
                  aria-label={`Admin for ${a.email}`}
                />
              </TableCell>
              <TableCell onClick={(e) => e.stopPropagation()}>
                {/* Human coach flag: unlocks /practice (Clients) for the account.
                    Unrelated to the AI Coach feature. */}
                <input
                  type="checkbox"
                  checked={a.is_practitioner ?? false}
                  onChange={(e) => patch(a.id, { is_practitioner: e.target.checked })}
                  className="cursor-pointer accent-primary h-4 w-4"
                  aria-label={`Coach for ${a.email}`}
                />
              </TableCell>
              <TableCell onClick={(e) => e.stopPropagation()}>
                {/* MCP access: lets this account connect an outside AI (Claude,
                    ChatGPT, agents) to its Clarumen data. Only works while the
                    MCP switch in Settings is on. Audited as mcp_access_changed. */}
                <input
                  type="checkbox"
                  checked={a.mcp_access ?? false}
                  onChange={(e) => patch(a.id, { mcp_access: e.target.checked })}
                  className="cursor-pointer accent-primary h-4 w-4"
                  aria-label={`MCP access for ${a.email}`}
                />
              </TableCell>
              <TableCell onClick={(e) => e.stopPropagation()}>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 w-7 p-0 text-destructive hover:bg-destructive/10"
                  onClick={() => openDelete(a.id, a.email)}
                  aria-label="Delete account"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </TableCell>
            </TableRow>
            {expanded.has(a.id) && (
              <TableRow>
                <TableCell colSpan={14} className="p-0">
                  <MetricsPanel accountId={a.id} />
                </TableCell>
              </TableRow>
            )}
          </Fragment>
        ))}
      </TableBody>
    </Table>

    <Dialog open={!!deleteTarget} onOpenChange={(o) => !o && !deleting && setDeleteTarget(null)}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-destructive">
            <AlertTriangle className="h-5 w-5" />
            Delete account permanently?
          </DialogTitle>
          <DialogDescription>
            This action cannot be undone. All data tied to this account will be deleted.
          </DialogDescription>
        </DialogHeader>

        {!preview ? (
          <div className="space-y-2 py-2">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        ) : (
          <div className="space-y-3 py-2">
            <div className="rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm">
              <div className="font-mono font-medium text-foreground">{preview.email}</div>
              <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
                <li>{preview.jobs} job{preview.jobs === 1 ? '' : 's'}</li>
                <li>{preview.coach_sessions} coach session{preview.coach_sessions === 1 ? '' : 's'}</li>
                <li>{preview.llm_calls} LLM call{preview.llm_calls === 1 ? '' : 's'} (deleted)</li>
                <li>{preview.feedback} feedback submission{preview.feedback === 1 ? '' : 's'}</li>
              </ul>
              <p className="mt-2 text-[10px] text-muted-foreground">
                Counts captured at time of preview — may drift if the user is active.
              </p>
            </div>
            <div className="space-y-1">
              <label htmlFor="confirm-delete" className="text-xs text-muted-foreground">
                Type <span className="font-mono font-medium text-foreground">{preview.email}</span> to confirm:
              </label>
              <input
                id="confirm-delete"
                type="text"
                value={confirmText}
                onChange={(e) => setConfirmText(e.target.value)}
                autoComplete="off"
                className="w-full rounded-md border border-input bg-card px-3 py-2 text-sm font-mono"
              />
            </div>
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => setDeleteTarget(null)} disabled={deleting}>
            Cancel
          </Button>
          <Button
            variant="destructive"
            onClick={confirmDelete}
            disabled={deleting || !preview || confirmText.trim() !== preview.email.trim()}
          >
            {deleting ? 'Deleting…' : 'Delete forever'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    </>
  )
}
